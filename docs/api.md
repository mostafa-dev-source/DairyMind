
# API and permissions

Start with `python start.py` in the project root. The launcher prepares and uses the project's `.venv`. FastAPI exposes the interactive schema at [local API docs](http://127.0.0.1:8000/docs) and the machine-readable document at [OpenAPI JSON](http://127.0.0.1:8000/openapi.json).

| Method and route | Result | Required role |
| --- | --- | --- |
| GET /api/health, /api/demo | Local service status and demo options | Public |
| POST /api/login, /api/logout | Start/end a local cookie session | Demo credentials |
| GET /api/session, /api/snapshot | Active identity and company-scoped data | Viewer |
| GET /api/history/weather | Synthetic historical weather series | Viewer |
| WS /ws | Initial and changing company snapshots | Viewer |
| POST /api/scenario | Apply one of seven presets or validated custom inputs | Operator |
| POST /api/simulation | Step, pause, resume, set speed or stop | Operator |
| POST /api/simulation | Reset or clear the emergency stop | Supervisor |
| POST /api/cooling | Change mode or request a validated duty override | Operator |
| POST /api/external/weather, /api/external/news | Refresh optional public evidence and record feed status | Operator |
| POST /api/decisions/{id} | Review a decision; status reflects execution or the counterparty | Supervisor |
| POST /api/decisions/{id}/explain | Deterministic or optional local explanation with structured evidence | Viewer |
| POST /api/batches/{id}/quality | Record a simulated QA hold, release or failure | Supervisor |
| POST /api/recovery | Stage a ranked route as a reviewable decision | Supervisor |
| POST /api/market/listings, /api/market/requirements | Publish to named recipient companies | Supervisor |
| POST /api/market/trades | Submit a purchase request or reply to a shared requirement | Supervisor |
| POST /api/market/trades/{id} | Give second approval, reject or withdraw | Supervisor |
| GET /api/evaluation | Run a separate 24–96 hour deterministic replay | Viewer |
| GET /api/waste-workflow/dataset | Download the company's built-in linked synthetic dataset as JSON | Viewer |
| GET /api/waste-workflow/industrial360/scenarios | List the provided scenario inputs and routine case | Viewer |
| GET /api/waste-workflow/industrial360/temperatures?day=YYYY-MM-DD | Read one historical 3-hour sensor day and linked asset events | Viewer |
| GET /api/waste-workflow/industrial360/notes | Read the dataset's supplied limitations | Viewer |
| POST /api/waste-workflow/runs?source=industrial360 | Queue one Dataset 360 run across all supported scenarios | Operator |
| POST /api/waste-workflow/runs?source=builtin | Queue an analysis of the built-in dataset | Operator |
| POST /api/waste-workflow/runs?source=upload&filename=... | Queue a raw CSV, JSON, JSONL or XLSX request body | Operator |
| GET /api/waste-workflow/runs/latest | Resume inspection of the latest company run | Viewer |
| GET /api/waste-workflow/runs/{id} | Read the audit trail and analysis outputs | Viewer |
| GET /api/waste-workflow/runs/{id}/events | Stream actual phase events with reconnect cursor `after` or `Last-Event-ID` | Viewer |
| POST /api/waste-workflow/runs/{id}/review | Record an `approve` or `decline` answer and optional notes, then generate the report | Supervisor |

Sign-in accepts JSON with fields `company`, `role` and `password`. Clients retain the same-origin HTTP-only session cookie for subsequent calls. Role permissions are cumulative. Input validation produces HTTP 422. Business-rule or stale-action conflicts produce HTTP 409. Session and permissions failures produce HTTP 401 or 403. Changing the role or company requires a new local session.

Waste runs are scoped to the session company. Upload contents stay in the analysis worker for the duration of processing. The SQLite audit trail retains the source fingerprint, supported outputs, evidence used in the analysis, execution timestamps and the reviewer’s decision. The report is informational and approval does not update inventory, ledger or marketplace state.

## Public inputs

- **Weather:** Climate Intelligence refreshes a seven-day hourly Open-Meteo forecast and optionally the historical archive for the selected GCC location. When it is too stale, incomplete or exhausted by the simulation clock, the factory resumes with the labeled scenario weather. Its uncertainty band is a sensitivity range. The public endpoint is appropriate for this non-commercial prototype. [Open-Meteo forecast documentation](https://open-meteo.com/en/docs) · [Open-Meteo service terms and plans](https://open-meteo.com/en/pricing)
- **Crisis feeds:** The screening layer reads GDELT DOC search results and BBC Middle East RSS. It validates outbound article links, deduplicates similar headlines and keeps publication and index timestamps distinct. Feed content is rendered as text and never enters an instruction prompt. [GDELT DOC API](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/) · [BBC Middle East RSS](https://feeds.bbci.co.uk/news/world/middle_east/rss.xml)
- **Ollama:** If a local Ollama service is available, set `DAIRYMIND_OLLAMA_MODEL` to an installed model. The Explain command sends the deterministic action rationale to loopback with a short output cap and falls back to the original rationale on failure. Approval, quantities and execution remain deterministic.

## Development

For live frontend changes, run `python -m uvicorn dairymind.api:app --host 127.0.0.1 --port 8000` and `npm run dev` in separate terminals. Vite proxies HTTP and WebSocket traffic to FastAPI. Run `python -m pytest -q --basetemp runtime/pytest` if the operating environment restricts access to the default temporary folder.
