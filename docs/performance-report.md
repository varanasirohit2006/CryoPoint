# CryoPoint features and performance

## Résumé bullet

> Built a Python and React browser automation tool that compiles verified AI actions into reusable Playwright workflows, replays them with zero model calls, and repairs individual steps after page changes.

## Features to show

- Compile successful browser actions into parameterized workflows and export them as Python. [Compiler](../backend/src/jit_ui/compiler/trace_compiler.py)
- Look up the active workflow in SQLite and validate the replay in a fresh Chromium context. [Routing and replay](../backend/src/jit_ui/runtime/service.py)
- Repair the failed step and publish a new version with a diff in the dashboard. [Repair](../backend/src/jit_ui/healing/surgical.py)
- Track timings and model calls, and stream updates to paginated run history. [Timing instrumentation](../backend/src/jit_ui/benchmarks/timing.py) · [Dashboard history](../frontend/src/useRunHistory.ts)

## Measured results

A local Gemini demo recorded these four outcomes on the seeded shop. Each row is one run.

| Stage | Time | Model calls |
| --- | ---: | ---: |
| Learn and compile | 28.17 s | 5 |
| Replay with new inputs | 4.49 s | 0 |
| Repair a blocking popup | 22.87 s | 2 |
| Replay the repaired version | 3.74 s | 0 |

The separate Windows fixture benchmark used the same eight requests per configuration and one untimed warm-up. All 32 measured runs verified their results with zero model calls. Fixture runs use scripted decisions.

| Chromium | Workers | p95 replay time | Verified replays per minute |
| --- | ---: | ---: | ---: |
| Fresh | 1 | 3.77 s | 17.1 |
| Reused | 1 | 2.50 s | 27.6 |
| Reused | 2 | 2.66 s | 47.8 |
| Reused | 4 | 3.65 s | 67.8 |

In a synthetic catalog of 1,000 workflows, SQLite exact-hit lookup measured 5.85 ms p95 with artifact validation. With 1,000 seeded runs and a 25-record page, the dashboard history payload dropped from 44,626 to 27,961 bytes after switching to summaries. These measurements come from the earlier local benchmark and depend on the test data and machine. Workspace measurements are under `.data/perf-evidence-83385ac34c1c41cbb2990c9b81ad4f7a/`.

## Run a local benchmark

Start the project and finish any in-progress demo runs before running the suite. The benchmark resets the local fixtures.

```powershell
.\.venv\Scripts\python.exe -m benchmarks.run_suite --trials 1 --sites shop --mutations obstacle --skip-baselines
```

The suite runs learn, replay, repair, and replay after repair. It writes JSON, CSV, HTML, and SVG reports under `.data/benchmarks/`. Run it without overrides for the full fixture matrix. Specify `--provider gemini` or `--provider ollama` to measure a configured model. [Benchmark runner](../benchmarks/run_suite.py)
