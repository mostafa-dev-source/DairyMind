
# Architecture

The supplied workspace was empty before implementation. It contained no Git metadata, source code, dataset, test suite, hardware dependencies or workspace instructions. DairyMind was built in the requested workspace as a local Python application with a compiled browser frontend.

~~~mermaid
flowchart LR
    W["Public weather and news"] --> V["Validation and provenance"]
    D["Synthetic history"] --> F["Chronological forecast models"]
    S["Factory events and virtual telemetry"] --> V
    F --> A["Seven specialized agents"]
    V --> A
    A --> E["Supervisor and decision engine"]
    E --> G["Independent safety checks"]
    G --> C["Automatic cooling simulation"]
    G --> H["Human approvals"]
    H --> X["Production, recovery and bilateral settlement"]
    C --> S
    X --> S
    S --> M["Telemetry, audit and evaluation"]
    M --> UI["React command center and Three.js twin"]
~~~

## Implementation decisions

- **Dataset-first waste workflow.** React Flow renders the primary intake, forecast, triage, prevention, recovery, review and report graph. It uses authenticated Server-Sent Events and a state endpoint for reconnection. Run records and node transitions are persisted in SQLite with a company scope. A new dataset is normalized for that run. Existing simulation, marketplace and operational review screens remain available from Factory Tools.

- **FastAPI and SQLite.** SQLite fits offline startup and supports foreign keys, write-ahead logging and atomic bilateral settlement. Historical facts use relational tables. Each company has a versioned JSON simulation aggregate for its hourly telemetry, inventory and decision lifecycle. Marketplace visibility, transactions and ledger entries use separate SQL tables. One local Uvicorn process owns the scheduler.
- **React and Three.js.** The six-zone factory is built from procedural equipment geometry. It can be orbited, zoomed and selected. Zone colors, sensor lights, fans and tank meters use the same server state as inventory and decisions. WebSocket snapshots and a reconnecting HTTP fallback serve the full command center. A selectable floor plan handles unavailable WebGL.
- **Separate time axes.** Synthetic factory events use Qatar time at UTC+03:00 with a fixed epoch. Provider readings retain their external UTC timestamps. When public weather is enabled, the forecast is aligned to the current simulation hour and advanced as a scenario input. Scenario presets restore the synthetic weather path.
- **Bounded calculations.** Each simulation tick is one hour. Public requests use fixed endpoints and bounded response sizes and socket timeouts. Forecast training uses seeded finite model fits. The production solver has three decision variables. Agent findings use validated schemas and collect numerics from the simulation, forecast and optimization services.
- **Decision lifecycle.** The supervisor compares temperature projections and sensor health with demand, available inputs and trade feasibility. It supersedes conflicting or stale recommendations and prioritizes a cold-chain hold over production. Approved production is scheduled for the next tick and operational limits are checked there. Recovery and marketplace transactions revalidate conditions immediately before execution. Agents return rule-based coordination by default. Configuring the optional local Ollama model adds a bounded, read-only rationale paraphrase.
- **Independent controls.** Cooling duty must be finite and within the simulator's defined 0–100% range. The heater-free model has a low-temperature cutoff and a minimum duty when a chilled zone is above its upper limit. Missing data blocks manual and predictive commands for that zone and activates a conservative fallback. Simulated emergencies pause clock execution, clear queued production and manual commands, and block marketplace settlement. QA holds block inventory use and trading. Temperature observations alone cannot release a batch.
- **Isolation.** A signed-in session is bound to one fictional company and one role. The API derives company scope from the session rather than client-provided company IDs. Listings and requirements use explicit recipient lists. Trade requests record the initiating company, with a second approval from the counterparty. The SQLite transaction updates both stocks, the offer, the trade state and exactly two offsetting ledger entries or rolls back. Settlement uses instantaneous stock posting after modeled route checks.
- **Evaluation.** Both strategies replay from identical operational fixtures and exogenous scenario inputs. Conventional uses reactive thermostats and weekly-seasonal or previous-day planning. Predictive cooling uses the upcoming temperature path, while production uses the demand estimator and a constrained linear program. The evaluation separates cooling and processing electricity.

## Known limitations

- Operating limits, prices, efficiencies, route lead times, calendar flags and QA documents are synthetic model parameters. Milk and processed products use simplified operating units; recovery and waste convert each unit to raw-milk equivalent through a documented material factor.
- The thermal model uses lumped zone masses and simplified cooling efficiency. It omits spatial airflow, humidity and microbial models. The twin displays risk estimates at the zone level. It has no engineering-grade plant calibration.
- The market ranking estimates route transit and quality feasibility. The transfer posts immediately when both parties approve. It does not run a distributed delivery or real payment process.
- News classification uses headline keywords, geography and publisher-domain hints. A supplier confirms any actual operational impact. Public sources affect advisory risk while scenario assumptions drive quantitative supplier capacity.
- The platform supports one local scheduler, SQLite and fictional workspace sign-in. It has no production identity provider, multi-process simulation coordination or PostgreSQL adapter. Keep the demo bound to loopback.
- Public providers and Ollama are optional. The prototype keeps operating with a labeled fallback. There is no paid API requirement or physical device integration.
