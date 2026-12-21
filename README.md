# DairyMind

**Predict. Prevent. Optimize.**

Industrial decision intelligence for dairy operations.

![Python](https://img.shields.io/badge/Python-3.11–3.13-3776AB?logo=python&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![Node.js](https://img.shields.io/badge/Node.js-22-339933?logo=nodedotjs&logoColor=white)
![Playwright](https://img.shields.io/badge/Browser_Testing-Playwright-2EAD33?logo=playwright&logoColor=white)
![Data](https://img.shields.io/badge/Demo_Data-Synthetic-64748B)

DairyMind is an industrial AI decision-support platform that combines predictive analytics, factory simulation, production planning and conditional recovery to help dairy manufacturers evaluate operational decisions before taking action.

It is designed around three practical questions:

- **How much should we produce?**
- **Where are we likely to lose product?**
- **Which feasible actions could prevent or reduce that loss?**

The system brings together historical sales, production records and temperature readings to forecast demand and waste, compare operating policies and estimate the financial consequences of proposed actions. Quality review and supervisor approval remain central to the decision process.

[Platform preview](#platform-preview) · [Capabilities](#core-capabilities) · [Quick start](#quick-start) · [Evaluation](#reproducibility-and-testing)

## Platform preview

![DairyMind Industrial Dataset 360 analysis workflow, showing dataset intake, waste prediction, material triage, quality review, demand planning, prevention, scenario comparison, recovery and human approval](docs/images/analysis-workflow.webp)

*Actual local application screenshot. The synthetic Dataset 360 workflow has completed its analysis and is awaiting human review. Node timings describe this demonstration, not a production performance benchmark.*

## Core capabilities

| Capability | Engineering purpose |
| --- | --- |
| Demand forecasting | Estimate product demand and support 30-day production planning |
| Waste prediction | Analyze historical observations to identify potential losses |
| Material triage | Separate surplus candidates, unsuitable stock and unresolved quality cases |
| Digital twin and simulation | Replay factory sensor readings and explore operational disruptions |
| Prevention planning | Identify feasible interventions and compare their expected outcomes |
| Paired scenario comparison | Evaluate operating plans under matched scenarios |
| Recovery optimization | Assess eligible remaining inventory and compare recovery routes |
| Human-in-the-loop review | Require supervisor decisions before finalizing a proposed plan |
| Financial reporting | Reconcile material quantities and estimate financial impact |

## Industrial use case

Consider a factory facing lower-than-expected demand while some inventory is approaching its expiry date.

DairyMind uses historical evidence and forecast outputs to evaluate whether the next production run could be reduced. It then compares operating policies, identifies potential waste, assesses eligible recovery options, and presents a proposed plan for supervisor review.

The same workflow can explore conditions such as refrigeration failures, power interruptions and demand shocks.

**All demonstration scenarios use synthetic factory data. Financial outcomes are modeled estimates, not independently validated savings from a real production facility.**

## Decision workflow

```mermaid
flowchart TD
    A[Dataset intake and validation] --> B[Waste prediction]
    B --> C[Material triage]
    C --> D[Surplus candidates]
    C --> E[Unsuitable stock]
    C --> F[Quality review]
    D --> G[Factory temperature evidence]
    E --> G
    F --> G
    G --> H[Demand and production planning]
    H --> I[Prevention plan]
    I --> J[Paired scenario comparison]
    J --> K[Remaining material reconciliation]
    K --> L[Eligible recovery routes]
    L --> M{Supervisor decision}
    M --> N[Financial report]
```

The workflow is designed to keep forecasts, quality evidence, feasible actions and financial calculations connected. Forecasting does not replace quality controls or authorize the recovery of unsuitable stock.

## Industrial Dataset 360

The primary demonstration uses a synthetic industrial dataset and historical sensor replay to explore the complete decision workflow.

- Historical production, demand and temperature observations
- Waste and demand forecasting
- Multiple operating and disruption scenarios
- Matched policy comparisons
- Separate future holdout scorecard
- Material reconciliation and conditional recovery
- Supervisor review and financial reporting

The application also includes Factory Tools for simulation, live twin, inventory, marketplace and operating-report demonstrations.

Read the [project documentation](docs/) for dataset provenance, assumptions, architecture, permissions and evaluation methodology.

## Quick start

### Prerequisites

- Python 3.11–3.13
- Node.js 22
- Git

### Run locally

```bash
git clone https://github.com/mostafa-dev-source/DairyMind.git
cd DairyMind
python start.py
```

When the local service is ready, open **http://127.0.0.1:8000** or the URL printed by the launcher.

The launcher prepares the Python virtual environment, installs missing runtime dependencies and builds the frontend when needed. On first start, the documented demonstration generates historical data and trains its forecasting models. After dependencies are installed, the local training and simulation demonstrations can run offline.

Optional launcher arguments:

```bash
python start.py --skip-build
python start.py --port 8080
```

### Explore the demonstration

1. Open the local command center.
2. Select **Load Dataset 360**.
3. Inspect the factory temperature evidence and demand and production forecast.
4. Open **Paired comparison** to compare operating policies.
5. When requested, review the proposed plan in the supervisor demo workspace.
6. Approve or decline the proposed action to complete the modeled financial report.

To explore a separate scenario, open **Factory Tools** and select **Load crisis demo**.

The application is configured as a local demonstration with fictional companies and demonstration roles. Its demo identity layer should not be treated as production authentication.

## Reproducibility and testing

From the project directory, activate the existing virtual environment. For Git Bash on Windows:

```bash
source .venv/Scripts/activate
python -m pip install -r requirements-dev.txt
```

Reproduce the exported dataset and evaluation:

```bash
python -m dairymind.cli export
python -m dairymind.cli evaluate --scenario combined --hours 48
```

Run the Python tests and frontend verification:

```bash
python -m pytest -q
npm ci
npm run build
npm run test:e2e
```

Install Playwright Chromium if needed:

```bash
npx playwright install chromium
```

The documented export creates linked CSV files under `runtime/dataset/`. The evaluation writes its traces and comparison results to `runtime/performance.json`. Review those results alongside the [project documentation](docs/) before drawing conclusions about model accuracy, savings or operational performance.

## Technology stack

| Layer | Tools |
| --- | --- |
| AI and data processing | Python, predictive analytics, forecasting and simulation |
| Frontend | TypeScript, Vite, Node.js |
| Testing | pytest, Playwright |
| Evaluation | Reproducible CLI experiments, comparison reports and holdout evaluation |

## Repository structure

```text
dairymind/           Python application, analytics and workflow logic
data/industrial360/ Demonstration dataset resources
docs/               Architecture, methodology and project documentation
frontend/           Frontend application
public/             Public frontend assets
tests/              Automated tests
start.py            Local application launcher
requirements.txt    Runtime Python dependencies
requirements-dev.txt Development and verification dependencies
package.json        Frontend dependencies and scripts
```

Generated caches, local runtime databases and build artifacts are not intended as application source files.

## Engineering principles

- **Evidence before action:** base recommendations on recorded observations and explicit assumptions.
- **Reproducibility:** retain evaluation methodology, scenario definitions and comparable outputs.
- **Operational feasibility:** consider quality constraints and material eligibility when proposing actions.
- **Human oversight:** present recommendations for review rather than automatically authorizing factory operations.
- **Transparent financial reporting:** distinguish estimated outcomes from measured real-world results.

## Project status and limitations

DairyMind is a portfolio engineering project and local industrial decision-support prototype. It illustrates how predictive AI, simulation and operational decision workflows can be integrated into one application.

It has not been represented as a validated deployment at a real dairy facility. Demonstration results depend on the synthetic dataset, scenario assumptions and configured operating policies. Production use would require real-data validation, food quality and safety controls, appropriate access management and operational testing.

---

Developed by **[Mostafa Kassem Bayram (MostafAI)](https://github.com/mostafa-dev-source)** — AI Engineer focused on applied AI, intelligent systems and optimization.
