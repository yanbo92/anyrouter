#!/usr/bin/env python3
"""
AnyRouter.top 自动签到脚本
"""

import asyncio
import json
import os
import re
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from dotenv import load_dotenv
from playwright.async_api import async_playwright

from notify import notify

load_dotenv()

CHECKIN_URL = 'https://anyrouter.top/api/user/checkin'
QUOTA_PER_DOLLAR = 500000


def is_panel_token(token):
	return isinstance(token, str) and re.fullmatch(r'nap_[A-Za-z0-9_-]+', token) is not None


def load_accounts():
	"""从环境变量加载多账号配置"""
	access_token = os.getenv('ANYROUTER_ACCESS_TOKEN', '').strip()
	accounts_str = os.getenv('ANYROUTER_ACCOUNTS')
	if not access_token and not accounts_str:
		print('ERROR: Set ANYROUTER_ACCESS_TOKEN or ANYROUTER_ACCOUNTS')
		return None

	try:
		accounts_data = [{'access_token': access_token}] if access_token else json.loads(accounts_str)

		# 检查是否为数组格式
		if not isinstance(accounts_data, list):
			print('ERROR: Account configuration must use array format [{}]')
			return None

		# 验证账号数据格式
		for i, account in enumerate(accounts_data):
			if not isinstance(account, dict):
				print(f'ERROR: Account {i + 1} configuration format is incorrect')
				return None
			if 'access_token' in account:
				if not is_panel_token(account['access_token']):
					print(f'ERROR: Account {i + 1}: expected a nap_ panel access token')
					return None
				continue
			cookies = parse_cookies(account.get('cookies', {}))
			if 'cookies' not in account or ('api_user' not in account and 'new_api_refresh' not in cookies):
				print(f'ERROR: Account {i + 1} missing required fields (cookies, api_user or new_api_refresh)')
				return None

		return accounts_data
	except Exception as e:
		print(f'ERROR: Account configuration format is incorrect: {e}')
		return None


def parse_cookies(cookies_data):
	"""解析 cookies 数据"""
	if isinstance(cookies_data, dict):
		return cookies_data

	if isinstance(cookies_data, list):
		return {
			str(cookie['name']): str(cookie['value'])
			for cookie in cookies_data
			if isinstance(cookie, dict) and cookie.get('name') and cookie.get('value') is not None
		}

	if isinstance(cookies_data, str):
		cookies_dict = {}
		cookie_attributes = {
			'domain',
			'expires',
			'httponly',
			'max-age',
			'path',
			'samesite',
			'secure',
		}
		for cookie in cookies_data.split(';'):
			if '=' in cookie:
				key, value = cookie.strip().split('=', 1)
				if key.lower() not in cookie_attributes:
					cookies_dict[key] = value
		return cookies_dict
	return {}


def refresh_auth_session(client, headers):
	"""使用新版 New API 的 refresh cookie 获取 dashboard auth bundle"""
	try:
		response = client.post(
			'https://anyrouter.top/api/user/auth/refresh',
			headers=headers,
			timeout=30,
		)
		if response.status_code != 200:
			return None

		payload = response.json()
		data = payload.get('data', {})
		access_token = data.get('access_token')
		session_id = data.get('session', {}).get('sid')
		user = data.get('user', {})
		if not access_token or not session_id:
			return None

		refreshed_headers = headers.copy()
		refreshed_headers.update(
			{
				'Authorization': f'Bearer {access_token}',
				'X-Auth-Session': session_id,
			}
		)
		return refreshed_headers, user
	except (httpx.HTTPError, json.JSONDecodeError, AttributeError, TypeError):
		return None


async def get_waf_cookies_with_playwright(account_name: str):
	"""使用 Playwright 获取 WAF cookies（隐私模式）"""
	print(f'[PROCESSING] {account_name}: Starting browser to get WAF cookies...')

	async with async_playwright() as p:
		context = await p.chromium.launch_persistent_context(
			user_data_dir=None,
			headless=False,
			user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36',
			viewport={'width': 1920, 'height': 1080},
			args=[
				'--disable-blink-features=AutomationControlled',
				'--disable-dev-shm-usage',
				'--disable-web-security',
				'--disable-features=VizDisplayCompositor',
				'--no-sandbox',
			],
		)

		page = await context.new_page()

		try:
			print(f'[PROCESSING] {account_name}: Step 1: Access login page to get initial cookies...')

			await page.goto('https://anyrouter.top/login', wait_until='networkidle')

			try:
				await page.wait_for_function('document.readyState === "complete"', timeout=5000)
			except Exception:
				await page.wait_for_timeout(3000)

			cookies = await page.context.cookies()

			waf_cookies = {}
			for cookie in cookies:
				if cookie['name'] in ['acw_tc', 'cdn_sec_tc', 'acw_sc__v2']:
					waf_cookies[cookie['name']] = cookie['value']

			print(f'[INFO] {account_name}: Got {len(waf_cookies)} WAF cookies after step 1')

			required_cookies = ['acw_tc', 'cdn_sec_tc', 'acw_sc__v2']
			missing_cookies = [c for c in required_cookies if c not in waf_cookies]

			if missing_cookies:
				print(f'[FAILED] {account_name}: Missing WAF cookies: {missing_cookies}')
				await context.close()
				return None

			print(f'[SUCCESS] {account_name}: Successfully got all WAF cookies')

			await context.close()

			return waf_cookies

		except Exception as e:
			print(f'[FAILED] {account_name}: Error occurred while getting WAF cookies: {e}')
			await context.close()
			return None


def get_user_info(client, headers):
	"""获取用户信息"""
	try:
		response = client.get('https://anyrouter.top/api/user/self', headers=headers, timeout=30)

		if response.status_code == 200:
			data = response.json()
			if data.get('success'):
				user_data = data.get('data', {})
				quota = round(user_data.get('quota', 0) / QUOTA_PER_DOLLAR, 2)
				used_quota = round(user_data.get('used_quota', 0) / QUOTA_PER_DOLLAR, 2)
				return {
					'quota': quota,
					'used_quota': used_quota,
					'display_text': f'💰 Current balance: ${quota}, Used: ${used_quota}'
				}
	except Exception as e:
		return {
			'error': str(e),
			'display_text': f'[FAIL] Failed to get user info: {str(e)[:50]}...'
		}
	return None


def panel_checkin_data(response, permission):
	"""读取签到响应，避免把边缘拦截页面或错误正文写入通知。"""
	if response.headers.get('x-tengine-error') or response.headers.get('content-type', '').startswith('text/html'):
		raise ValueError(f'站点返回 HTML 或边缘层错误（HTTP {response.status_code}）')
	if response.status_code == 401:
		raise ValueError('访问令牌认证失败（HTTP 401）')
	if response.status_code == 403:
		raise ValueError(f'请求被拒绝（HTTP 403），请核对令牌的「钱包 → {permission}」权限')
	if response.status_code != 200:
		raise ValueError(f'请求失败（HTTP {response.status_code}）')

	try:
		payload = response.json()
	except ValueError:
		raise ValueError('签到接口未返回有效 JSON') from None
	if not isinstance(payload, dict) or payload.get('success') is not True:
		raise ValueError('签到接口返回失败')
	data = payload.get('data')
	if not isinstance(data, dict):
		raise ValueError('签到响应缺少数据')
	return data


def check_in_with_panel_token(token, account_name, waf_cookies):
	"""用面板访问令牌查询状态，按需签到并读取余额。"""
	headers = {
		'Authorization': f'Bearer {token}',
		'Accept': 'application/json, text/plain, */*',
		'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36',
		'Referer': 'https://anyrouter.top/dashboard/overview',
		'Origin': 'https://anyrouter.top',
		'Sec-Fetch-Dest': 'empty',
		'Sec-Fetch-Mode': 'cors',
		'Sec-Fetch-Site': 'same-origin',
	}
	month = datetime.now(ZoneInfo('Asia/Shanghai')).strftime('%Y-%m')

	with httpx.Client(timeout=30.0) as client:
		try:
			client.cookies.update(waf_cookies)
			response = client.get(CHECKIN_URL, params={'month': month}, headers=headers)
			data = panel_checkin_data(response, '查看')
			if data.get('enabled') is False:
				raise ValueError('站点未开启签到')
			stats = data.get('stats')
			if not isinstance(stats, dict) or not isinstance(stats.get('checked_in_today'), bool):
				raise ValueError('签到响应缺少今日签到状态')

			reward = 0
			result = '今日已签到'
			if not stats['checked_in_today']:
				response = client.post(CHECKIN_URL, headers=headers)
				data = panel_checkin_data(response, '编辑')
				awarded = data.get('quota_awarded')
				result = '签到成功'
				if type(awarded) in (int, float):
					reward = round(awarded / QUOTA_PER_DOLLAR, 2)
					result += f'，奖励 ${reward:g}'

			user_info = get_user_info(client, headers)
			if user_info and 'quota' in user_info:
				result += f'\n💰 当前余额: ${user_info["quota"]:g}\n📊 已用额度: ${user_info["used_quota"]:g}'
			else:
				user_info = None
				result += '\n余额查询不可用'
			print(f'[SUCCESS] {account_name}: {result}')
			return True, result, reward, user_info
		except httpx.HTTPError as error:
			reason = f'网络请求失败（{type(error).__name__}）'
		except ValueError as error:
			reason = str(error)
		print(f'[FAILED] {account_name}: {reason}')
		return False, reason, 0, None


async def check_in_account(account_info, account_index):
	"""为单个账号执行签到操作

	Returns:
		tuple: (success: bool, user_info: str, reward: float, current_info: dict)
		       success - 签到是否成功
		       user_info - 用户信息文本
		       reward - 签到奖励金额
		       current_info - 当前余额和已用额度
	"""
	account_name = f'Account {account_index + 1}'
	print(f'\n[PROCESSING] Starting to process {account_name}')

	if 'access_token' in account_info:
		waf_cookies = await get_waf_cookies_with_playwright(account_name)
		if not waf_cookies:
			print(f'[FAILED] {account_name}: Unable to get WAF cookies')
			return False, '获取边缘 Cookie 失败', 0, None
		return check_in_with_panel_token(account_info['access_token'], account_name, waf_cookies)

	# 解析账号配置
	cookies_data = account_info.get('cookies', {})
	api_user = str(account_info.get('api_user', '') or '')

	# 解析用户 cookies
	user_cookies = parse_cookies(cookies_data)
	if not user_cookies:
		print(f'[FAILED] {account_name}: Invalid configuration format')
		return False, None, 0, None

	if not api_user and 'new_api_refresh' not in user_cookies:
		print(f'[FAILED] {account_name}: API user identifier not found')
		return False, None, 0, None

	# 步骤1：获取 WAF cookies
	waf_cookies = await get_waf_cookies_with_playwright(account_name)
	if not waf_cookies:
		print(f'[FAILED] {account_name}: Unable to get WAF cookies')
		return False, None, 0, None

	# 步骤2：使用 httpx 进行 API 请求
	client = httpx.Client(http2=True, timeout=30.0)

	try:
		# 合并 WAF cookies 和用户 cookies
		all_cookies = {**waf_cookies, **user_cookies}
		client.cookies.update(all_cookies)

		headers = {
			'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36',
			'Accept': 'application/json, text/plain, */*',
			'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
			'Accept-Encoding': 'gzip, deflate, br, zstd',
			'Referer': 'https://anyrouter.top/dashboard/overview',
			'Origin': 'https://anyrouter.top',
			'Connection': 'keep-alive',
			'Sec-Fetch-Dest': 'empty',
			'Sec-Fetch-Mode': 'cors',
			'Sec-Fetch-Site': 'same-origin',
		}
		if api_user:
			headers['new-api-user'] = api_user

		# 新版 New API 使用 refresh cookie 换取短期 dashboard token。
		refreshed_auth = None
		if 'new_api_refresh' in user_cookies:
			refreshed_auth = refresh_auth_session(client, headers)
			if not refreshed_auth:
				print(f'[FAILED] {account_name}: New API refresh cookie is expired or invalid (HTTP 401)')
				return False, None, 0, None
			headers, refreshed_user = refreshed_auth
			if not api_user and refreshed_user.get('id') is not None:
				api_user = str(refreshed_user['id'])
			if api_user:
				headers['new-api-user'] = api_user

		# 获取签到前的用户信息
		user_info_before = get_user_info(client, headers)
		user_info_text = "信息获取失败"

		if user_info_before and 'display_text' in user_info_before:
			print(user_info_before['display_text'])

		print(f'[NETWORK] {account_name}: Executing check-in')

		# 更新签到请求头
		checkin_headers = headers.copy()
		checkin_headers.update({'Content-Type': 'application/json', 'X-Requested-With': 'XMLHttpRequest'})

		response = client.post(CHECKIN_URL, headers=checkin_headers, timeout=30)
		if response.status_code == 404:
			# Keep compatibility with the legacy New API route during rollout.
			response = client.post('https://anyrouter.top/api/user/sign_in', headers=checkin_headers, timeout=30)

		print(f'[RESPONSE] {account_name}: Response status code {response.status_code}')

		# 获取签到后的用户信息
		user_info_after = get_user_info(client, headers)

		# 构建当前用户信息文本
		reward = 0  # 默认奖励为0
		if user_info_before and user_info_after:
			before_quota = user_info_before.get('quota', 0)
			after_quota = user_info_after.get('quota', 0)
			reward = after_quota - before_quota

		current_info = user_info_after or user_info_before
		if current_info:
			current_quota = current_info.get('quota', 0)
			current_used = current_info.get('used_quota', 0)
			user_info_text = f"""🆔 账户ID: {api_user}
💰 当前余额: ${current_quota}
📊 已用额度: ${current_used}
🎁 本次奖励: ${reward}"""

		if response.status_code == 200:
			try:
				result = response.json()
				if result.get('ret') == 1 or result.get('code') == 0 or result.get('success'):
					print(f'[SUCCESS] {account_name}: Check-in successful!')
					return True, user_info_text, reward, current_info
				else:
					error_msg = result.get('msg', result.get('message', 'Unknown error'))
					print(f'[FAILED] {account_name}: Check-in failed - {error_msg}')
					return False, user_info_text, reward, current_info
			except json.JSONDecodeError:
				# 如果不是 JSON 响应，检查是否包含成功标识
				if 'success' in response.text.lower():
					print(f'[SUCCESS] {account_name}: Check-in successful!')
					return True, user_info_text, reward, current_info
				else:
					print(f'[FAILED] {account_name}: Check-in failed - Invalid response format')
					return False, user_info_text, reward, current_info
		else:
			if response.status_code == 401:
				print(f'[FAILED] {account_name}: Check-in failed - session cookie expired or invalid (HTTP 401)')
			else:
				print(f'[FAILED] {account_name}: Check-in failed - HTTP {response.status_code}')
			return False, user_info_text, reward, current_info

	except Exception as e:
		error_msg = f'Error occurred during check-in process - {str(e)[:50]}...'
		print(f'[FAILED] {account_name}: {error_msg}')
		user_info_text = f'🆔 账户ID: {api_user}\n❌ 处理异常: {str(e)[:50]}...'
		return False, user_info_text, 0, None
	finally:
		client.close()


async def main():
	"""主函数"""
	# 设置时区
	tz = ZoneInfo('Asia/Shanghai')
	start_time = datetime.now(tz)

	print('[SYSTEM] AnyRouter.top multi-account auto check-in script started')
	print(f'[TIME] Execution time: {start_time.strftime("%Y-%m-%d %H:%M:%S")}')

	# 加载账号配置
	accounts = load_accounts()
	if not accounts:
		print('[FAILED] Unable to load account configuration, program exits')
		sys.exit(1)

	print(f'[INFO] Found {len(accounts)} account configurations')

	# 为每个账号执行签到
	success_count = 0
	total_count = len(accounts)
	notification_content = []
	total_reward = 0  # 总奖励金额
	rewards_per_account = []  # 各账号奖励明细
	title_user_info = None

	for i, account in enumerate(accounts):
		try:
			success, user_info, reward, current_info = await check_in_account(account, i)
			if success:
				success_count += 1
			if i == 0:
				title_user_info = current_info
			total_reward += reward  # 累计奖励
			rewards_per_account.append(reward)
			# 收集通知内容
			status = '✅' if success else '❌'
			account_result = f'{status} Account {i + 1}'
			if user_info:
				account_result += f'\n{user_info}'
			notification_content.append(account_result)
		except Exception as e:
			print(f'[FAILED] Account {i + 1} processing exception: {e}')
			notification_content.append(f'❌ Account {i + 1} exception: {str(e)[:50]}...')

	# 构建通知内容
	end_time = datetime.now(tz)
	time_info = f'⏰ 执行时间: {end_time.strftime("%Y-%m-%d %H:%M:%S %Z")}'

	# 构建详细的通知内容
	notification_lines = [
		'🔔 AnyRouter 多账号自动签到报告',
		'=' * 36,
		time_info,
		'',
		'📊 账号详情:',
		'-' * 20,
	]

	# 添加每个账号的详细信息
	if notification_content:
		for content in notification_content:
			notification_lines.append(content)
			notification_lines.append('')
	else:
		notification_lines.append('❌ 未获取到账号信息')
		notification_lines.append('')

	# 添加统计摘要
	notification_lines.extend([
		'📈 统计摘要:',
		'-' * 20,
		f'✅ 签到成功: {success_count}/{total_count}',
		f'❌ 签到失败: {total_count - success_count}/{total_count}',
		''
	])

	if success_count == total_count:
		result_status = '成功'
		notification_lines.append('🎉 所有账号签到成功！')
	elif success_count > 0:
		result_status = '部分成功'
		notification_lines.append('⚠️  部分账号签到成功')
	else:
		result_status = '失败'
		notification_lines.append('🚨 所有账号签到失败')

	notification_lines.append('')
	notification_lines.append('📱 本通知由 AnyRouter 自动签到脚本发送')

	formatted_content = '\n'.join(notification_lines)

	print(formatted_content)

	# 使用容差避免浮点误差导致的误判
	def _nonzero(r):
		try:
			return abs(float(r)) > 1e-6
		except Exception:
			return False

	has_reward = any(_nonzero(r) for r in rewards_per_account)
	has_failure = success_count < total_count

	# 每次签到完成后都发送通知
	if total_count == 1:
		status_text = '成功' if success_count == 1 else '失败'
		title = status_text
		if success_count == 1:
			reward_text = f'{round(total_reward, 2):g}'
			title += f'｜+${reward_text}'
		if title_user_info:
			quota_text = f'{title_user_info.get("quota", 0):g}'
			used_text = f'{title_user_info.get("used_quota", 0):g}'
			title += f'｜余额{quota_text}｜已用{used_text}'
	else:
		title = f'AnyRouter 签到{result_status} ({success_count}/{total_count}) - 奖励${round(total_reward, 2)} - {end_time.strftime("%Y-%m-%d %H:%M:%S")}'

	reason = []
	if has_reward:
		reason.append(f"余额变化 ${round(total_reward, 2)}")
	if has_failure:
		reason.append(f"签到失败 {total_count - success_count}个账号")
	if not reason:
		reason.append('签到完成')
	print(f'\n[NOTIFICATION] 发送 Bark 通知 - 原因: {", ".join(reason)}')
	notify.push_message(title, formatted_content)

	# 设置退出码
	sys.exit(0 if success_count > 0 else 1)


def run_main():
	"""运行主函数的包装函数"""
	try:
		asyncio.run(main())
	except KeyboardInterrupt:
		print('\n[WARNING] Program interrupted by user')
		sys.exit(1)
	except Exception as e:
		print(f'\n[FAILED] Error occurred during program execution: {e}')
		sys.exit(1)


if __name__ == '__main__':
	run_main()
