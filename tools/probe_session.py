import asyncio
import json
import os

from playwright.async_api import async_playwright


async def main():
	cookies = json.loads(os.environ['ANYROUTER_SESSION_PROBE'])
	async with async_playwright() as playwright:
		browser = await playwright.chromium.launch(headless=True)
		context = await browser.new_context()
		page = await context.new_page()
		try:
			await page.goto('https://anyrouter.top/login', wait_until='networkidle', timeout=60000)
			await context.add_cookies(
				[
					{'name': name, 'value': value, 'domain': 'anyrouter.top', 'path': '/'}
					for name, value in cookies.items()
				]
			)
			result = await page.evaluate(
				"""async () => {
					const refresh = await fetch('/api/user/auth/refresh', {
						method: 'POST',
						credentials: 'include',
					});
					let refreshBody = null;
					try { refreshBody = await refresh.json(); } catch (_) {}
					const refreshData = refreshBody?.data ?? {};
					const candidates = [
						refreshData.token,
						refreshData.access_token,
						refreshData.accessToken,
						refreshBody?.token,
						refreshBody?.access_token,
					].filter(value => typeof value === 'string' && value);
					const response = await fetch('/api/user/self', {credentials: 'include'});
					let body = null;
					try { body = await response.json(); } catch (_) {}
					const bearerStatuses = [];
					for (const token of candidates) {
						const bearer = await fetch('/api/user/self', {
							credentials: 'include',
							headers: {Authorization: `Bearer ${token}`},
						});
						bearerStatuses.push(bearer.status);
					}
					return {
						refreshStatus: refresh.status,
						refreshKeys: Object.keys(refreshBody ?? {}),
						refreshDataKeys: Object.keys(refreshData),
						status: response.status,
						success: body?.success === true,
						id: body?.data?.id ?? null,
						username: body?.data?.username ?? null,
						bearerStatuses,
					};
				}"""
			)
			print(json.dumps(result, ensure_ascii=True))
		finally:
			await browser.close()


if __name__ == '__main__':
	asyncio.run(main())
