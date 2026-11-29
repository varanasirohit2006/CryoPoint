"""Read API contract, event reconnection, and generated artifact boundaries."""

from datetime import datetime, timezone
from fastapi.testclient import TestClient
import httpx
from unittest.mock import patch

from jit_ui.api.main import create_app
from jit_ui.config import Settings
from jit_ui.domain.models import RunRecord, RunStatus, TaskRequest
from jit_ui.runtime.service import RuntimeService
from jit_ui.storage.repository import Repository, run_feed


def test_provider_health_caches_probes_and_allows_an_explicit_refresh(tmp_path):
    settings = Settings(_env_file=None, data_dir=tmp_path, embedding_backend="exact")
    calls = []
    original_client = httpx.AsyncClient

    def probe(request):
        calls.append(request.url.path)
        return httpx.Response(200, json={"models": [{"name": settings.ollama_model}]})

    def local_client(**kwargs):
        assert kwargs["trust_env"] is False
        return original_client(**kwargs, transport=httpx.MockTransport(probe))

    with patch("jit_ui.api.main.httpx.AsyncClient", side_effect=local_client):
        with TestClient(create_app(settings)) as client:
            assert client.get("/api/ready").json()["worker_running"]
            assert calls == []
            assert client.get("/api/health").json()["providers"]["ollama"]["configured"]
            assert client.get("/api/health").json()["providers"]["ollama"]["configured"]
            assert calls == ["/api/tags"]
            assert client.get("/api/health?refresh=true").json()["providers"]["ollama"]["installed"]
            assert calls == ["/api/tags", "/api/tags"]


def test_testbed_proxy_ignores_malformed_system_proxy_env(tmp_path, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "localhost,.localhost,127.0.0.1,127.0.0.0/8,[::1],::1")
    settings = Settings(_env_file=None, data_dir=tmp_path, embedding_backend="exact")
    original_client = httpx.AsyncClient

    def probe(request):
        return httpx.Response(200, json={"ok": True, "path": request.url.path})

    def local_client(**kwargs):
        # httpx skips env-proxy parsing when a transport is injected, so the
        # guard must be asserted directly: NO_PROXY with [::1] raises InvalidURL.
        assert kwargs.get("trust_env") is False
        return original_client(**kwargs, transport=httpx.MockTransport(probe))

    with patch("jit_ui.api.main.httpx.AsyncClient", side_effect=local_client):
        with TestClient(create_app(settings)) as client:
            mutated = client.post("/api/testbed/mutations", json={"site_id": "shop", "mutation": "obstacle"})
            assert mutated.status_code == 200
            assert mutated.json()["path"] == "/api/mutations"
            reset = client.post("/api/testbed/reset", json={})
            assert reset.status_code == 200
            assert reset.json()["path"] == "/api/reset"


def test_api_validation_reconnect_and_artifact_boundaries(tmp_path):
    settings = Settings(_env_file=None, data_dir=tmp_path, embedding_backend="exact")
    runtime = RuntimeService(settings)
    run = RunRecord(request=TaskRequest(site_id="shop", goal_id="search_products", task="Search shoes",
                     parameters={"product_name": "shoes"}, provider="fixture"), status=RunStatus.CANCELLED)
    runtime.repository.save_run(run)
    first = runtime.repository.add_event(run.run_id, "mode", {"mode": "COLD"})
    last = runtime.repository.add_event(run.run_id, "status", {"status": "CANCELLED"})
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "private.json").write_text('{"private":true}', encoding="utf-8")
    with TestClient(create_app(settings, service=runtime)) as client:
        assert len(client.get("/api/sites").json()) == 4
        assert client.get("/api/runs/missing").status_code == 404
        response = client.post("/api/runs", json={"site_id": "shop", "goal_id": "ship_order",
            "task": "Invalid goal", "parameters": {"product_name": "shoes"}, "provider": "fixture"})
        assert response.status_code == 422
        assert client.get("/api/runs").json()[0]["run_id"] == run.run_id
        with client.websocket_connect(f"/api/runs/{run.run_id}/events?after_seq={first.sequence}") as stream:
            assert stream.receive_json()["sequence"] == last.sequence
        assert client.get("/api/artifacts/cache/private.json").status_code == 404
        assert client.get("/api/artifacts/runs/%2e%2e/%2e%2e/cache/private.json").status_code == 404


def test_history_backfills_legacy_runs_and_reconnects_from_persisted_sequence(tmp_path):
    settings = Settings(_env_file=None, data_dir=tmp_path, embedding_backend="exact")
    repository = Repository(settings)
    request = TaskRequest(site_id="shop", goal_id="search_products", task="Search shoes", provider="fixture")
    stamp = datetime(2026, 1, 1, tzinfo=timezone.utc)
    first = RunRecord(run_id="a", request=request, status=RunStatus.SUCCEEDED, created_at=stamp)
    second = RunRecord(run_id="b", request=request, status=RunStatus.SUCCEEDED, created_at=stamp,
                       result={"large_output": "x" * 1000})
    for run in (first, second):
        repository.save_run(run)
    run_feed.drop(repository.engine)  # The legacy database has runs but no history index.
    repository.close()

    runtime = RuntimeService(settings)
    with TestClient(create_app(settings, service=runtime)) as client:
        page = client.get("/api/run-history", params={"limit": 1}).json()
        assert [item["run_id"] for item in page["runs"]] == ["b"]
        assert "result" not in page["runs"][0]
        assert client.get("/api/runs/b").json()["result"] == second.result
        older = client.get("/api/run-history", params={"limit": 1, "before": page["next_cursor"]}).json()
        assert [item["run_id"] for item in older["runs"]] == ["a"]
        assert older["next_cursor"] is None
        assert client.get("/api/run-history", params={"before": "bad"}).status_code == 422

        cursor = page["cursor"]
        runtime.repository.save_run(first)
        assert client.get("/api/run-history/updates", params={"after_seq": cursor}).json() == {
            "runs": [], "cursor": cursor,
        }
        first.status = RunStatus.FAILED
        runtime.repository.save_run(first)
        with client.websocket_connect(f"/api/run-history/updates?after_seq={cursor}") as stream:
            update = stream.receive_json()
            assert [(item["run_id"], item["status"]) for item in update["runs"]] == [("a", "FAILED")]
            cursor = update["cursor"]
        second.status = RunStatus.CANCELLED
        runtime.repository.save_run(second)

    with TestClient(create_app(settings)) as client:
        update = client.get("/api/run-history/updates", params={"after_seq": cursor}).json()
        assert [item["run_id"] for item in update["runs"]] == ["b"]
        assert update["cursor"] > cursor
