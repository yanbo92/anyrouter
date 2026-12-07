import asyncio
import json
import re

import httpx
import pytest

import checkin
from notify import NotificationKit


@pytest.mark.parametrize('case', ['submitted', 'already_checked_in', 'edge_error'])
def test_panel_token_checkin_sends_bark(case, monkeypatch, capsys):
	token = 'nap_test'
	bark_url = 'https://bark.example/test'
	monkeypatch.setenv('ANYROUTER_ACCESS_TOKEN', token)
	monkeypatch.setenv('ANYROUTER_ACCOUNTS', 'unused legacy configuration')
	monkeypatch.setenv('BARK_URL', bark_url)
	for name in ['PUSHPLUS_TOKEN', 'SERVERPUSHKEY', 'DINGDING_WEBHOOK', 'FEISHU_WEBHOOK', 'WEIXIN_WEBHOOK']:
		monkeypatch.delenv(name, raising=False)
	monkeypatch.setattr(checkin, 'notify', NotificationKit())

	async def get_waf_cookies(account_name):
		return {'acw_tc': 'waf1', 'cdn_sec_tc': 'waf2', 'acw_sc__v2': 'waf3'}

	monkeypatch.setattr(checkin, 'get_waf_cookies_with_playwright', get_waf_cookies)

	requests = []
	notifications = []

	def respond(request):
		if str(request.url) == bark_url:
			assert request.method == 'POST'
			assert 'Authorization' not in request.headers
			notifications.append(json.loads(request.content))
			return httpx.Response(200)

		assert request.url.host == 'anyrouter.top'
		assert request.headers['Authorization'] == f'Bearer {token}'
		assert all(name in request.headers['Cookie'] for name in ['acw_tc=', 'cdn_sec_tc=', 'acw_sc__v2='])
		requests.append((request.method, request.url.path))

		if request.url.path == '/api/user/self':
			if case == 'already_checked_in':
				return httpx.Response(403, json={'success': False, 'code': 'ACCESS_TOKEN_SCOPE_DENIED'})
			return httpx.Response(200, json={'success': True, 'data': {'quota': 50000000, 'used_quota': 2500000}})
		assert request.url.path == '/api/user/checkin'
		if request.method == 'POST':
			return httpx.Response(200, json={'success': True, 'data': {'quota_awarded': 12500000}})

		assert re.fullmatch(r'\d{4}-\d{2}', request.url.params['month'])
		if case == 'edge_error':
			return httpx.Response(200, headers={'Content-Type': 'text/html'}, text=f'<script>success; {token}</script>')
		return httpx.Response(
			200,
			json={
				'success': True,
				'data': {'enabled': True, 'stats': {'checked_in_today': case == 'already_checked_in'}},
			},
		)

	client = httpx.Client
	monkeypatch.setattr(httpx, 'Client', lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs))

	with pytest.raises(SystemExit) as result:
		asyncio.run(checkin.main())

	assert len(notifications) == 1
	bark = notifications[0]
	assert bark['group'] == 'AnyRouter'
	assert token not in bark['body']
	assert token not in capsys.readouterr().out
	if case == 'edge_error':
		assert result.value.code == 1
		assert requests == [('GET', '/api/user/checkin')]
		assert 'HTML 或边缘层错误' in bark['body']
	elif case == 'already_checked_in':
		assert result.value.code == 0
		assert requests == [('GET', '/api/user/checkin'), ('GET', '/api/user/self')]
		assert '今日已签到' in bark['body']
		assert '余额查询不可用' in bark['body']
	else:
		assert result.value.code == 0
		assert requests == [('GET', '/api/user/checkin'), ('POST', '/api/user/checkin'), ('GET', '/api/user/self')]
		assert '奖励 $25' in bark['body']
		assert '当前余额: $100' in bark['body']


def test_account_list_allows_panel_tokens_and_existing_cookies(monkeypatch):
	accounts = [{'access_token': 'nap_test'}, {'cookies': {'session': 'example'}, 'api_user': '12345'}]
	monkeypatch.delenv('ANYROUTER_ACCESS_TOKEN', raising=False)
	monkeypatch.setenv('ANYROUTER_ACCOUNTS', json.dumps(accounts))

	assert checkin.load_accounts() == accounts
