import asyncio
import json
import os

from playwright.async_api import async_playwright


async def main():
	async with async_playwright() as playwright:
		browser = await playwright.chromium.launch(headless=True)
		context = await browser.new_context()
		page = await context.new_page()
		try:
			await page.goto('https://anyrouter.top/login', wait_until='networkidle', timeout=60000)
			await context.add_cookies(
				[
					{
						'name': 'session',
						'value': os.environ['ANYROUTER_SESSION_PROBE'],
						'domain': 'anyrouter.top',
						'path': '/',
					}
				]
			)
			result = await page.evaluate(
				"""async () => {
					const response = await fetch('/api/user/self', {credentials: 'include'});
					let body = null;
					try { body = await response.json(); } catch (_) {}
					return {
						status: response.status,
						success: body?.success === true,
						id: body?.data?.id ?? null,
						username: body?.data?.username ?? null,
					};
				}"""
			)
			print(json.dumps(result, ensure_ascii=True))
		finally:
			await browser.close()


if __name__ == '__main__':
	asyncio.run(main())
