
# DairyMind AI

DairyMind AI opens as a dataset-driven industrial waste workflow. **DairyMind Industrial Dataset 360** is the primary demonstration. It connects a historical sensor replay, 30-day waste and demand forecasts, paired operating policies and conditional recovery to an audited financial report. Factory Tools opens the existing simulation, live twin, inventory, marketplace and operating reports.

## Run locally

Use Python 3.11–3.13 and Node.js 22. From the project directory in PowerShell or Git Bash, run:

~~~bash
python start.py
~~~

Open [the local command center](http://127.0.0.1:8000). The launcher creates or reuses the project's `.venv` and installs any missing runtime dependencies there. The first start builds the frontend, generates 546 days of history and trains the forecast models. Training, simulation and the crisis demo run offline after installation. Press Ctrl+C to stop the server.

Use `python start.py --skip-build` to reuse an existing frontend build or `python start.py --port 8080` to select a different loopback port.

The default workspace is **Hayat Dairy → Supervisor**. Use the company selector at the bottom of the sidebar to switch to one of the other fictional companies or a lower-permission role. The default demo password is `dairy-demo`. `DAIRYMIND_DEMO_PASSWORD` replaces it and disables the introductory auto-login. Demo users can choose any workspace and role for the walkthrough. Treat this identity layer as part of the local fixture.

## Walk through the demo

1. Open the command center and select **Load Dataset 360**. The workflow evaluates every supported scenario together. **Choose file** runs the same evidence checks on a compatible upload.
2. Inspect **Factory temperatures**, **Demand & production**, and **Paired comparison**. Expand individual cases to see recorded evidence, stress assumptions, results and production plans. The Dataset 360 comparison includes a separate future holdout scorecard.
3. Select **Review plan** when the analysis requests a Supervisor decision. Approve or decline the plan to produce the financial report.
4. Choose **Factory Tools** and **Load crisis demo** to run the existing [factory simulation demonstration](docs/demo.md).

- [Architecture, decisions and limitations](docs/architecture.md)
- [Dataset 360 source audit and calculation methodology](docs/industrial360.md)
- [Startup, API and permissions](docs/api.md)
- [Waste workflow upload format, forecasts and assumptions](docs/data.md#waste-workflow-dataset)

**Load legacy demo** opens the earlier seven-day example. An upload needs 150 consecutive demand observations per product for 30-day planning. Shorter histories can still support seven-day loss forecasts or evidence review.
- [Development progress and future integration roadmap](docs/progress.md)
- [Reproducible performance evaluation](docs/performance.md)

## Reproduce the dataset and report

Run these commands using the virtual environment's Python interpreter. Install `requirements-dev.txt` in that environment to run Pytest.

~~~text
python -m dairymind.cli export
python -m dairymind.cli evaluate --scenario combined --hours 48
python -m pytest -q
npm run build
npm run test:e2e
~~~

The export produces linked CSVs under `runtime/dataset`. The report writes `runtime/performance.json` with both traces and the comparison table. The active database and model cache live under `runtime` by default. Set `DAIRYMIND_DB` to a separate file for an independent demo run. The browser tests use isolated databases. They use Edge when installed on Windows, or Playwright Chromium, which you can install with `npx playwright install chromium`.
