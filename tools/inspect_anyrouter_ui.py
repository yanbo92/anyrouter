#!/usr/bin/env python3
"""Read-only inspection of the current AnyRouter console controls."""

import asyncio
import json
import os
import re
import sys

if hasattr(sys.stdout, 'reconfigure'):
	sys.stdout.reconfigure(encoding='utf-8')

from playwright.async_api import async_playwright


def parse_cookies(value):
	if isinstance(value, dict):
		return value
	if isinstance(value, str):
		return {
			key.strip(): item.strip()
			for item in value.split(';')
			if '=' in item
			for key, item in [item.split('=', 1)]
		}
	return {}


async def main():
	accounts = json.loads(os.environ['ANYROUTER_ACCOUNTS'])
	account = accounts[0]
	user_cookies = parse_cookies(account.get('cookies', {}))
	api_user = str(account.get('api_user', ''))

	async with async_playwright() as playwright:
		browser = await playwright.chromium.launch(headless=True)
		context = await browser.new_context(viewport={'width': 1920, 'height': 1080})
		page = await context.new_page()
		api_requests = []
		api_responses = []
		request_payloads = []

		def capture_request(request):
			if '/api/' in request.url:
				api_requests.append(f'{request.method} {request.url}')
				if request.method in {'POST', 'PUT', 'PATCH'}:
					try:
						payload = request.post_data_json if request.post_data else None
					except Exception:
						payload = None
					keys = sorted(payload) if isinstance(payload, dict) else []
					request_payloads.append((request.method, request.url, keys))

		def capture_response(response):
			if '/api/' not in response.url:
				return
			api_responses.append((response.status, response.request.method, response.url))

		page.on('request', capture_request)
		page.on('response', capture_response)
		await page.goto('https://anyrouter.top/login', wait_until='networkidle', timeout=60000)
		waf_cookies = await context.cookies()
		await context.add_cookies(
			[
				{
					'name': name,
					'value': value,
					'domain': 'anyrouter.top',
					'path': '/',
				}
				for name, value in user_cookies.items()
			]
		)
		await page.goto('https://anyrouter.top/console/personal', wait_until='networkidle', timeout=60000)
		await page.wait_for_timeout(2000)

		print(f'URL {page.url}')
		print(f'TITLE {await page.title()}')
		print(f'WAF_COOKIE_NAMES {[cookie["name"] for cookie in waf_cookies]}')
		print(f'USER_COOKIE_NAMES {sorted(user_cookies)}')
		print(f'API_USER_PRESENT {bool(api_user)}')
		print('VISIBLE_BUTTONS')
		for text in await page.locator('button:visible').all_inner_texts():
			cleaned = ' '.join(text.split())
			if cleaned:
				print(f'- {cleaned}')
		print('VISIBLE_LINKS')
		for text in await page.locator('a:visible').all_inner_texts():
			cleaned = ' '.join(text.split())
			if cleaned:
				print(f'- {cleaned}')
		print('PAGE_TEXT')
		print((await page.locator('body').inner_text())[:12000])
		print('VISIBLE_INPUTS')
		for input_locator in await page.locator('input:visible').all():
			print(await input_locator.evaluate(
				"element => ({type: element.type, name: element.name, id: element.id, placeholder: element.placeholder, autocomplete: element.autocomplete})"
			))
		print('FORMS')
		for form in await page.locator('form:visible').all():
			print(await form.evaluate("element => ({action: element.action, method: element.method, html: element.outerHTML.slice(0, 4000)})"))
		print('API_REQUESTS')
		for request in dict.fromkeys(api_requests):
			print(f'- {request}')
		print('API_RESPONSES')
		for status, method, url in api_responses:
			print(f'- {status} {method} {url}')
		print('REQUEST_PAYLOAD_KEYS')
		for method, url, keys in request_payloads:
			print(f'- {method} {url} keys={keys}')
		username = page.locator('input[name="username"]:visible')
		password = page.locator('input[name="password"]:visible')
		if await username.count() and await password.count():
			await username.fill('probe@example.invalid')
			await password.fill('invalid-probe-password')
			await page.get_by_role('button', name='Sign in', exact=True).click()
			await page.wait_for_timeout(2000)
		print('AFTER_PROBE_URL', page.url)
		print('AFTER_PROBE_REQUESTS')
		for request in dict.fromkeys(api_requests):
			print(f'- {request}')
		print('AFTER_PROBE_RESPONSES')
		for status, method, url in api_responses:
			print(f'- {status} {method} {url}')
		print('AFTER_PROBE_PAYLOAD_KEYS')
		for method, url, keys in request_payloads:
			print(f'- {method} {url} keys={keys}')
		print('CHECKIN_ROUTE_PROBES')
		for path in ['/api/user/checkin', '/api/user/sign_in']:
			try:
				probe = await page.evaluate(
					"path => fetch(path, {method: 'GET', credentials: 'include'}).then(response => response.status)",
					path,
				)
			except Exception as error:
				probe = type(error).__name__
			print(f'- GET {path} => {probe}')
		print('SCRIPT_API_REFERENCES')
		script_urls = await page.evaluate(
			"performance.getEntriesByType('resource').map(entry => entry.name).filter(name => name.includes('.js'))"
		)
		for script_url in dict.fromkeys(script_urls):
			print(f'- {script_url}')
		for script_url in script_urls:
			try:
				content = await page.evaluate("url => fetch(url).then(response => response.text())", script_url)
			except Exception:
				continue
			for match in re.finditer(r'.{0,100}/api/.{0,160}', content):
				print(f'- {script_url.rsplit("/", 1)[-1]}: {" ".join(match.group().split())}')
			for match in re.finditer(r'.{0,120}(?:sign.?in|login|username|password).{0,180}', content, re.IGNORECASE):
				print(f'- AUTH {script_url.rsplit("/", 1)[-1]}: {" ".join(match.group().split())}')
		await browser.close()


if __name__ == '__main__':
	asyncio.run(main())
