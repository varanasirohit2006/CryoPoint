"""Blocked runs can request a visible retry and resume a manual step from the dashboard."""
import asyncio
import copy
import json
import os
import socket
from urllib.parse import parse_qs, urlparse

import pytest
from playwright.async_api import async_playwright

from jit_ui.config import Settings
from jit_ui.domain.sites import public_sites


def _dashboard_available() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 5173), timeout=0.2):
            return True
    except (OSError, TimeoutError):
        return False


@pytest.mark.skipif(os.environ.get("JIT_RUN_BROWSER_TESTS") != "1", reason="Enable routed dashboard browser tests")
@pytest.mark.parametrize("compile_workflow", [True, False])
async def test_retry_with_browser_preserves_task_and_provider_and_selects_the_new_run(tmp_path, compile_workflow):
    if not _dashboard_available():
        pytest.skip("Dashboard server is not running at http://127.0.0.1:5173/")
    request = {"site_id":"web", "goal_id":"web_search", "task":"Search Google for sample topic",
        "parameters":{"query":"sample topic"}, "provider":"ollama", "mode":"auto", "interactive":False,
        "target_url":"https://www.google.com/", "automation_id":"test-set", "compile_workflow":compile_workflow}
    blocked = {"run_id":"manual-blocked", "request":request, "automation_id":"test-set", "status":"BLOCKED",
        "mode":"COLD", "created_at":"2026-11-22T12:00:00Z", "error_code":"SITE_BLOCKED", "sequence":2,
        "error":"Google requires an access verification challenge.",
        "metrics":{"duration_ms":1000, "model_calls":1, "input_tokens":100, "output_tokens":10,
                   "actions":1, "healed_steps":0, "simulated":False, "token_usage_complete":True}}
    older = copy.deepcopy(blocked)
    older.update(run_id="manual-older", status="SUCCEEDED", sequence=1, created_at="2026-11-21T12:00:00Z")
    older["request"]["parameters"]["query"] = "Older archived fixture"
    runs, submitted, confirmations = [blocked, older], [], []
    older_started = asyncio.Event()
    release_older = asyncio.Event()
    stream_connected = asyncio.Event()
    caught_up = asyncio.Event()
    history_sockets = []
    legacy_polls = []

    async def respond(route):
        url = urlparse(route.request.url)
        path = url.path
        if path == "/api/health":
            data = {"worker_running":True, "providers":{
                "gemini":{"configured":True, "model":"gemini-test"},
                "ollama":{"configured":True, "available":True, "model":"ollama-test"},
                "fixture":{"configured":True, "simulated":True}}}
        elif path == "/api/sites":
            data = public_sites(Settings(_env_file=None))
        elif path == "/api/runs" and route.request.method == "POST":
            payload = route.request.post_data_json
            submitted.append(payload)
            new = copy.deepcopy(blocked)
            new.update(run_id="manual-retry", request=payload, status="AWAITING_CONFIRMATION", error=None, error_code=None,
                sequence=3, created_at="2026-11-22T12:01:00Z",
                pending_confirmation={"manual":True, "label":"Manual verification required", "details":"Complete verification in the automation browser."})
            runs.insert(0,new)
            data = {key:value for key, value in new.items() if key != "sequence"}
            history_sockets[0].send(json.dumps({"runs":[summary(new)], "cursor":3}))
        elif path.endswith("/confirmation"):
            confirmations.append(route.request.post_data_json)
            runs[0].update(status="RUNNING", pending_confirmation=None, sequence=4)
            data = runs[0]
        elif path == "/api/run-history":
            if url.query:
                data = {"runs":[summary(older)], "cursor":2, "next_cursor":None}
                older_started.set()
                await release_older.wait()
            else:
                data = {"runs":[summary(runs[0])], "cursor":runs[0]["sequence"], "next_cursor":"older"}
        elif path == "/api/run-history/updates":
            cursor = int(parse_qs(url.query)["after_seq"][0])
            if cursor == 3 and confirmations:
                caught_up.set()
            changes = [summary(run) for run in reversed(runs) if run["sequence"] > cursor]
            data = {"runs":changes, "cursor":changes[-1]["sequence"] if changes else cursor}
        elif path == "/api/runs":
            legacy_polls.append(path)
            data = runs
        elif path.startswith("/api/runs/"):
            data = next(run for run in runs if run["run_id"] == path.split("/")[-1])
        elif path == "/api/tasks/preview":
            data = {**route.request.post_data_json, "parameters":{}, "target_url":"https://www.google.com/"}
        else:
            data = []
        await route.fulfill(content_type="application/json", body=json.dumps(data))

    def summary(run):
        return {key: value for key, value in run.items() if key not in {"result", "pending_confirmation"}}

    def connect_history(websocket):
        history_sockets.append(websocket)
        stream_connected.set()

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        try:
            page = await browser.new_page(viewport={"width":1440,"height":1050})
            await page.route("**/api/**", respond)
            await page.route_web_socket("**/api/runs/**/events*", lambda socket:None)
            await page.route_web_socket("**/api/run-history/updates*", connect_history)
            await page.goto("http://127.0.0.1:5173/", wait_until="domcontentloaded")
            retry = page.get_by_role("button", name="Retry with browser", exact=True)
            await retry.wait_for()
            await asyncio.wait_for(stream_connected.wait(), 5)
            await page.get_by_role("button", name="Load older runs", exact=True).click()
            await asyncio.wait_for(older_started.wait(), 5)
            await retry.click()
            assert len(submitted) == 1
            assert submitted[0] == {**request,"interactive":True,"mode":"auto" if compile_workflow else "cold"}
            resume = page.get_by_role("button", name="Resume automation", exact=True)
            await resume.wait_for()
            release_older.set()
            await page.get_by_text("Older archived fixture", exact=True).wait_for()
            await resume.click()
            await page.get_by_test_id("run-status").filter(has_text="Running").wait_for()
            assert confirmations == [{"approve":True}]
            await history_sockets[0].close(code=1000)
            await asyncio.wait_for(caught_up.wait(), 5)
            assert runs[0]["run_id"] == "manual-retry"
            assert legacy_polls == []
            website = page.get_by_test_id("site-select")
            await website.select_option("web")
            toggle = page.get_by_role("checkbox", name="Show browser for manual steps", exact=True)
            await toggle.check()
            await page.wait_for_function("localStorage.getItem('jit-ui.manual-browser') === 'true'")
            await page.reload(wait_until="domcontentloaded")
            await website.select_option("web")
            assert await toggle.is_checked()
            await page.screenshot(path=str(tmp_path/"manual-retry-dashboard.jpg"))
        finally:
            release_older.set()
            await browser.close()
