import asyncio
import json
import os

from playwright.async_api import async_playwright


async def main():
	cookies = json.loads(os.environ['ANYROUTER_SESSION_PROBE'])
	api_users = ['11690', '14562', '80244']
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
				"""async (apiUsers) => {
					const results = [];
					for (const apiUser of apiUsers) {
						const response = await fetch('/api/user/self', {
							credentials: 'include',
							headers: {'new-api-user': apiUser},
						});
						let body = null;
						try { body = await response.json(); } catch (_) {}
						results.push({status: response.status, success: body?.success === true, id: body?.data?.id ?? null});
					}
					return results;
				}""",
				api_users,
			)
			print(json.dumps(result, ensure_ascii=True))
		finally:
			await browser.close()


if __name__ == '__main__':
	asyncio.run(main())
