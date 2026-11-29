# CryoPoint

CryoPoint learns browser tasks with AI, saves the steps as reusable Playwright scripts, and can repair individual steps after a page change.

## Run the demo

On Windows, install Python 3.12+ and Node.js 22.12+, then run these commands in PowerShell from the project directory.

```powershell
.\scripts\setup.ps1
.\scripts\dev.ps1
```

Open the dashboard. It starts on **Chaos Shop** with **Offline demo** selected. The demo uses scripted decisions and needs no API key. [Open the dashboard](http://127.0.0.1:5173)

1. Select **Learn fresh** and click **Run workflow**. CryoPoint saves the verified steps for finding shoes under ₹5,000.
2. Change the product to `backpack` and the maximum price to `3500`. Select **Compiled only** and run again to see the new matches and zero model calls.
3. Under **Chaos controls**, select **Blocking popup** and click **Apply mutation**. Run the same task again to repair the failed step. Reapply the popup and rerun to see the saved repair handle it. In **Workflow library**, inspect the new version's **Repair diff** or download the Python script.

Press Ctrl+C in the terminal when you finish. For real model decisions, set `JIT_GEMINI_API_KEY` in `.env` or run a configured Ollama vision model, then select that provider in the dashboard.

## How it works

1. Playwright observes the page and records the actions that complete the task. [Browser session](backend/src/jit_ui/browser/session.py)
2. The compiler replaces values such as the product name with parameters and saves the workflow and generated Python. [Compiler](backend/src/jit_ui/compiler/trace_compiler.py)
3. The runtime finds matching workflows in SQLite and replays them. It checks the result before reporting success. [Runtime](backend/src/jit_ui/runtime/service.py)
4. If a locator fails after a page change, repair starts at that step in the same browser session. A verified repair becomes a new workflow version. [Repair](backend/src/jit_ui/healing/surgical.py)

The React dashboard lives in `frontend/`. The two local demo sites live in `chaos_testbed/`. The FastAPI and Playwright implementation lives in `backend/`.

## Tests and measurements

Run the Python checks, TypeScript checks, and production builds.

```powershell
.\scripts\check.ps1
```

For benchmark commands, measured results, and a résumé bullet, see the [feature and performance report](docs/performance-report.md).
