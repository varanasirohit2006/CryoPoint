# CryoPoint performance implementation report

CryoPoint now records per-phase timings, reuses Chromium for headless replay, and routes cached workflows through SQLite indexes. It also supports bounded concurrent fixture replay, DOM-first exploration with vision fallback, and incremental dashboard history. The final Chromium-enabled suite passed **319 tests**.

## Implemented features and résumé bullets

### 1. Phase timing and regression checks

Runtime metrics capture queue wait, routing, browser setup, observation, model calls, actions, verification, manual waits, compilation, repair, and cleanup. Benchmark reports include per-phase samples and median/p95 summaries. The Chromium smoke test checks goal completion, timing coverage, and zero model calls during hot replay. [Run metrics](../backend/src/jit_ui/domain/models.py) · [Benchmark reports](../benchmarks/report_generator.py) · [Chromium smoke checks](../backend/tests/test_performance_browser.py)

> Instrumented a Playwright workflow compiler with 13 runtime phase timings, percentile benchmarks, and Chromium regression coverage for verified zero-inference replay.

### 2. Warm Chromium with isolated contexts

Headless replay can reuse a Chromium process while creating a fresh Playwright context for each run. Browser tests verified cookie and local-storage isolation and recovery after a disconnect. Interactive runs keep dedicated browser sessions. [Chromium lifecycle](../backend/src/jit_ui/browser/chromium.py) · [Browser session](../backend/src/jit_ui/browser/session.py)

> Reduced p95 replay latency from 3.77 s to 2.50 s in a matched local benchmark by reusing Chromium with isolated Playwright contexts.

### 3. Indexed workflow routing

SQLite narrows the candidate set by site, goal, scope, simulation status, and intent before the runtime reads artifacts. Existing catalogs are backfilled, and publication or activation updates the index. The selected workflow still passes checksum and compatibility checks. [Runtime routing](../backend/src/jit_ui/runtime/service.py) · [Workflow storage](../backend/src/jit_ui/storage/repository.py)

> Built version-aware SQLite routing for compiled browser workflows and achieved 5.85 ms p95 exact-hit lookup in a 1,000-workflow synthetic catalog with artifact validation.

### 4. Bounded concurrent replay

Independent read-only hot replays against the local Chaos Shop can use multiple worker slots. Each run gets its own context and can be cancelled independently. Cold runs, interactive runs, and state-changing runs keep exclusive scheduling. Repairs use a lock and version checks when publishing. [Execution queue](../backend/src/jit_ui/runtime/service.py) · [Concurrency tests](../backend/tests/test_runtime_service.py)

> Increased verified fixture throughput from 27.6 to 67.8 replays per minute by scaling from one to four async workers with isolated browser contexts.

### 5. DOM-first exploration with vision fallback

The optional DOM-first policy sends clearly labeled controls as text. Ambiguous controls and rejected text decisions trigger a fresh visual observation. A Chromium test with a mocked provider verified the fallback after an invalid target and confirmed the requested result independently. [Exploration policy](../backend/src/jit_ui/exploration/explorer.py) · [Fallback test](../backend/tests/test_performance_browser.py)

> Implemented DOM-first browser decisions with screenshot fallback for rejected proposals and independently verified task completion.

### 6. Resumable dashboard updates and paginated history

The dashboard fetches a page of run summaries, loads details for the selected run, and streams changed summaries. A persisted SQLite cursor allows reconnects to catch up. Browser tests covered reconnects and loading an older page while a newly submitted run remained selected. [Run history client](../frontend/src/useRunHistory.ts) · [History API](../backend/src/jit_ui/api/main.py) · [Dashboard browser tests](../backend/tests/test_manual_dashboard.py)

> Built resumable run updates and cursor-paginated history for a React dashboard, reducing the initial JSON payload by 37.3% at the same page size in a 1,000-run fixture test.

## Local fixture measurements

Each replay configuration used the same eight requests against the seeded Chaos Shop and one untimed warm-up. All **32 measured replays** verified their results with **zero model calls**. Replay time measures worker execution. Batch throughput includes queueing.

| Chromium | Workers | Batch time | p95 replay time | p95 queue wait | Verified replays/min |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fresh | 1 | 28.11 s | 3.77 s | 23.03 s | 17.1 |
| Warm | 1 | 17.40 s | 2.50 s | 14.42 s | 27.6 |
| Warm | 2 | 10.03 s | 2.66 s | 7.76 s | 47.8 |
| Warm | 4 | 7.08 s | 3.65 s | 3.78 s | 67.8 |

The p95 figures describe these local samples on Windows. The replay comparison used real Chromium and the fixture provider. DOM-first correctness used a mocked provider.

### Workflow lookup and dashboard payload

The lookup comparison used eight trials per case after seeding and backfilling a synthetic catalog. The full-scan baseline opened and verified every active workflow artifact in the Windows workspace. Local filesystem caching affects those timings.

| Workflows | Case | Full artifact scan p95 | Indexed lookup p95 |
| ---: | --- | ---: | ---: |
| 100 | Hit | 3,504.58 ms | 8.08 ms |
| 100 | Miss | 453.60 ms | 1.27 ms |
| 1,000 | Hit | 30,464.09 ms | 5.85 ms |
| 1,000 | Miss | 3,739.22 ms | 1.50 ms |

With 1,000 seeded runs and 25 records per request, the legacy full-record response used 44,626 bytes and the new summary page used 27,961 bytes. An empty HTTP catch-up response used 25 bytes. The WebSocket sends a batch when run summaries change.

Raw measurements and replay CSV are available locally under `.data/perf-evidence-83385ac34c1c41cbb2990c9b81ad4f7a/`.

## Verification and configuration

- **319 tests passed** with Chromium enabled and the dashboard served from its production build. Ruff, both TypeScript checks, and both frontend builds passed.
- GitHub Actions is configured to serve the built dashboard during the browser suite. [CI checks](../.github/workflows/ci.yml)
- Warm headless replay is enabled by default. Set `JIT_REPLAY_WORKERS=2` or `4` to try parallel read-only hot replays with the Fixture provider on the local shop. Set `JIT_DOM_FIRST=true` to try the DOM-first policy on cold runs. The runtime reads these settings at startup. [Example configuration](../.env.example)
