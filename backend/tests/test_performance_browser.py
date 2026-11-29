"""Offline Chromium regression benchmarks for replay and observation policies."""

import asyncio
import os

import pytest

from jit_ui.browser import BrowserSession
from jit_ui.config import Settings
from jit_ui.domain.models import ActionSpec, ProviderResponse, RunMode, RunStatus, TaskRequest
from jit_ui.providers.fixture import FixtureProvider
from jit_ui.runtime.service import RuntimeService, TERMINAL


pytestmark = pytest.mark.skipif(os.environ.get("JIT_RUN_BROWSER_TESTS") != "1", reason="Enable Chromium smoke checks")


SHOP = """<!doctype html>
<label>Search products <input id="query" type="search"></label>
<button id="search">Search</button>
<label>Max price <input id="price" type="number" value="5000"></label>
<button id="apply">Apply filters</button>
<label for="sort">Sort by</label><select id="sort">
  <option value="rating_desc">Top rated</option><option value="price_asc">Lowest price</option>
</select>
<section data-testid="search-results" data-query="" data-max-price="5000" data-sort-by="rating_desc">
  <article data-testid="product-card" data-price="42" data-rating="4" data-product-name="">Fixture product</article>
</section>
<script>
const results = document.querySelector('section');
const query = document.querySelector('#query');
document.querySelector('#search').onclick = () => {
  results.dataset.query = query.value;
  results.firstElementChild.dataset.productName = query.value;
};
document.querySelector('#apply').onclick = () => { results.dataset.maxPrice = document.querySelector('#price').value };
document.querySelector('#sort').onchange = event => { results.dataset.sortBy = event.target.value };
</script>"""


class RoutedShop(BrowserSession):
    async def open(self):
        self.defer_navigation = True
        await super().open()
        await self._context.route("**/shop", lambda route: route.fulfill(content_type="text/html", body=SHOP))
        await self.page.goto(self.site["start_url"])
        return self


def request(product: str, *, mode="cold", provider="fixture"):
    return TaskRequest(
        site_id="shop", goal_id="search_products", task="Search the fixture catalog", mode=mode, provider=provider,
        parameters={"product_name": product, "max_price": 500, "sort_by": "price_asc"},
    )


async def run(runtime, task):
    submitted = await runtime.submit(task)
    async with asyncio.timeout(35):
        while True:
            record = runtime.repository.get_run(submitted.run_id)
            if record.status in TERMINAL:
                assert record.status == RunStatus.SUCCEEDED, record.error
                return record
            await asyncio.sleep(.05)


async def test_replay_smoke_measures_phases_reuses_browser_and_restarts_after_disconnect(tmp_path):
    configuration = Settings(_env_file=None, data_dir=tmp_path, embedding_backend="exact")
    replay_browsers = []

    class ContextProbe(RoutedShop):
        async def open(self):
            await super().open()
            if self.shared_chromium:
                replay_browsers.append(self._browser)
                assert not await self._context.cookies()
                assert await self.page.evaluate("localStorage.getItem('probe')") is None
                await self._context.add_cookies([{"name": "probe", "value": "private", "url": self.site["start_url"]}])
                await self.page.evaluate("localStorage.setItem('probe', 'private')")
            return self

    runtime = RuntimeService(configuration, session_factory=ContextProbe)
    await runtime.start()
    try:
        learned = await run(runtime, request("shoes"))
        assert learned.workflow_id
        assert {"actions", "observation", "model", "verification", "compilation"} <= learned.metrics.phase_timings_ms.keys()

        async def replay(product):
            hot = request(product, mode="hot").model_copy(update={"workflow_id": learned.workflow_id})
            result = await run(runtime, hot)
            assert result.mode == RunMode.HOT and result.metrics.model_calls == 0
            assert result.result["query"] == product
            assert {"queue_wait", "routing", "browser_setup", "browser_startup", "browser_context", "cleanup"} <= result.metrics.phase_timings_ms.keys()
            return result

        assert not (await replay("backpacks")).metrics.browser_reused
        assert (await replay("coats")).metrics.browser_reused
        assert replay_browsers[0] is replay_browsers[1]
        await replay_browsers[1].close()
        assert not (await replay("umbrellas")).metrics.browser_reused
        assert replay_browsers[2] is not replay_browsers[1]
    finally:
        await runtime.stop()


async def test_dom_first_uses_real_text_observations_and_retries_invalid_targets_with_vision(tmp_path):
    captures = []

    class MockModel(FixtureProvider):
        async def decide(self, observation, task, history, instruction=""):
            captures.append(bool(observation.screenshot_base64))
            if len(captures) == 1:
                self.attempts_total += 1
                return ProviderResponse(action=ActionSpec(action="fill", target_index=999, value_ref="product_name"))
            return await super().decide(observation, task.model_copy(update={"provider": "fixture"}), history, instruction)

    configuration = Settings(_env_file=None, data_dir=tmp_path, embedding_backend="exact", dom_first=True)
    runtime = RuntimeService(configuration, session_factory=RoutedShop, provider_factory=lambda *args: MockModel())
    await runtime.start()
    try:
        finished = await run(runtime, request("backpacks", provider="ollama"))
        assert captures[:2] == [False, True] and not all(captures[2:])
        assert finished.metrics.vision_decisions == sum(captures)
        assert finished.metrics.dom_decisions == len(captures) - sum(captures)
        assert finished.metrics.model_calls == len(captures)
        assert finished.result["query"] == "backpacks"
    finally:
        await runtime.stop()
