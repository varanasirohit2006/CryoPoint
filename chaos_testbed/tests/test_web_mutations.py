"""Browser regressions for applying interface changes to the local fixtures."""

import asyncio
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.async_api import Error, async_playwright, expect


DIST = Path(__file__).resolve().parents[2] / "chaos_testbed" / "web" / "dist"
pytestmark = pytest.mark.skipif(
    os.environ.get("JIT_RUN_BROWSER_TESTS") != "1",
    reason="Enable Chromium checks with a built testbed frontend",
)


def state(name="none", *, generation=0, visible=False):
    return {"mutations": {"shop": {"mutation": name, "seed": 7, "generation": generation, "modal_visible": visible}}}


@pytest.fixture
async def storefront():
    if not (DIST / "index.html").is_file():
        pytest.skip("Build the testbed frontend before running browser checks")
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        try:
            page = await browser.new_page()

            async def serve(route):
                path = urlsplit(route.request.url).path
                if path == "/shop":
                    await route.fulfill(path=DIST / "index.html")
                elif path.startswith("/assets/"):
                    await route.fulfill(path=DIST / "assets" / Path(path).name)
                elif path == "/api/products":
                    await route.fulfill(json={"products": [], "query": "", "max_price": None, "sort_by": "rating_desc", "count": 0})
                else:
                    await route.fulfill(status=404, body="Fixture route not found")

            await page.route("http://127.0.0.1:3000/**", serve)
            yield page
        finally:
            await browser.close()


async def test_original_controls_wait_for_the_active_interface(storefront):
    requested, release = asyncio.Event(), asyncio.Event()

    async def read_state(route):
        requested.set()
        await release.wait()
        await route.fulfill(json=state("compound", generation=1, visible=True))

    await storefront.route("**/api/state", read_state)
    try:
        await storefront.goto("http://127.0.0.1:3000/shop", wait_until="domcontentloaded")
        await asyncio.wait_for(requested.wait(), 5)
        assert await storefront.get_by_test_id("search-input").count() == 0
        release.set()
        await expect(storefront.get_by_test_id("control-7-search-input")).to_be_attached()
        await expect(storefront.get_by_role("dialog")).to_be_visible()
        assert await storefront.get_by_test_id("search-input").count() == 0
    finally:
        release.set()


async def test_apply_updates_the_controls_while_a_state_poll_is_pending(storefront):
    pending, release, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()
    current = state()
    first_read = True

    async def read_state(route):
        nonlocal first_read
        snapshot = current
        if first_read:
            first_read = False
            await route.fulfill(json=snapshot)
            return
        pending.set()
        await release.wait()
        try:
            await route.fulfill(json=snapshot)
        except Error:
            # The page can cancel the superseded read when it applies a change.
            pass
        finally:
            finished.set()

    async def mutate(route):
        nonlocal current
        current = state("copy_mutation", generation=1)
        await route.fulfill(json=current)

    await storefront.route("**/api/state", read_state)
    await storefront.route("**/api/mutations", mutate)
    try:
        await storefront.goto("http://127.0.0.1:3000/shop", wait_until="domcontentloaded")
        await storefront.get_by_role("button", name="Testbed controls", exact=False).click()
        await asyncio.wait_for(pending.wait(), 5)
        await storefront.get_by_role("combobox", name="UI mutation").select_option("copy_mutation")
        changed = storefront.get_by_role("textbox", name="Budget limit").or_(storefront.get_by_role("spinbutton", name="Budget limit"))
        await expect(changed).to_be_visible(timeout=2000)
        release.set()
        await asyncio.wait_for(finished.wait(), 5)
        await expect(changed).to_be_visible()
    finally:
        release.set()


async def test_stale_dismissal_leaves_the_new_modal_visible(storefront):
    current = state("obstacle", generation=1, visible=True)
    release = asyncio.Event()
    first_read = True

    async def read_state(route):
        nonlocal first_read
        if first_read:
            first_read = False
            await route.fulfill(json=current)
            return
        await release.wait()
        try:
            await route.fulfill(json=current)
        except Error:
            pass

    async def dismiss(route):
        nonlocal current
        assert route.request.post_data_json["generation"] == 1
        current = state("compound", generation=2, visible=True)
        await route.fulfill(json=current)

    await storefront.route("**/api/state", read_state)
    await storefront.route("**/api/mutations/dismiss", dismiss)
    try:
        await storefront.goto("http://127.0.0.1:3000/shop", wait_until="domcontentloaded")
        await storefront.get_by_role("button", name="Continue browsing").click()
        await expect(storefront.get_by_test_id("control-7-search-input")).to_be_attached(timeout=2000)
        await expect(storefront.get_by_role("dialog")).to_be_visible()
    finally:
        release.set()
