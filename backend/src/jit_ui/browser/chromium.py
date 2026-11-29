"""Own a headless Chromium process shared by independent browser contexts."""

import asyncio
from contextlib import suppress

from jit_ui.config import Settings


async def launch_chromium(playwright, settings: Settings):
    options = {"headless": settings.browser_headless}
    if not settings.browser_headless:
        options["args"] = ["--start-maximized"]
    if settings.chromium_path:
        options["executable_path"] = settings.chromium_path
    return await playwright.chromium.launch(**options)


class WarmChromium:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._lock = asyncio.Lock()
        self._playwright = None
        self._browser = None

    async def acquire(self):
        from playwright.async_api import async_playwright

        async with self._lock:
            if self._browser is not None and self._browser.is_connected():
                return self._browser, True
            await self._close_process()
            try:
                self._playwright = await async_playwright().start()
                self._browser = await launch_chromium(self._playwright, self.settings)
            except BaseException:
                await self._close_process()
                raise
            return self._browser, False

    async def _close_process(self):
        timeout = self.settings.browser_close_timeout_seconds
        browser, self._browser = self._browser, None
        playwright, self._playwright = self._playwright, None
        if browser is not None:
            with suppress(Exception):
                await asyncio.wait_for(browser.close(), timeout)
        if playwright is not None:
            with suppress(Exception):
                await asyncio.wait_for(playwright.stop(), timeout)

    async def close(self):
        async with self._lock:
            await self._close_process()
