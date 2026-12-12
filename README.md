# Talent Market Scout Agent

An evidence-first recruiting intelligence agent built with **LangGraph**, **LangChain**, and **Pydantic v2** that converts ambiguous hiring requests into calibrated, recruiter-ready **JSON + Markdown** talent market briefs. Rather than guessing missing criteria or letting an LLM invent statistics, it pauses via modern LangGraph `interrupt()` checkpoints for clarification and optional plan review, fetches live postings across multiple providers via `@tool`, and computes every count, percentile, skill frequency, and confidence label deterministically in Python.

- **Live Web App (Vercel):** https://talent-market-scout-agent.vercel.app
- **Live API Docs (Render Swagger):** https://talent-market-scout-api.onrender.com/docs (`GET /health`: https://talent-market-scout-api.onrender.com/health)
- **1-Page Architectural Write-Up:** [WRITEUP.md](WRITEUP.md)
- **Official Live Sample Runs:** [samples/](samples/)

---

## Implemented Capabilities & Code Map

| Capability | Implementation Details | Source Files |
| :--- | :--- | :--- |
| **LangGraph Orchestration** | 10-node `StateGraph` (`compile_scout_graph`) with typed `ScoutState` (`operator.add` batch fan-in + explicit list replacement for `run_notes`/`api_errors`) and `BatchState` | [src/graph/workflow.py](src/graph/workflow.py), [src/state.py](src/state.py) |
| **HITL Pause #1 (Clarification)** | Modern `interrupt()` + `Command(resume=...)` backed by `MemorySaver`; asks 1–3 targeted questions on generic roles, broad states, or omitted locations, with vague-answer fallback defaults | [src/graph/nodes.py](src/graph/nodes.py), [src/graph/routers.py](src/graph/routers.py) |
| **HITL Pause #2 (Plan Approval)** | Optional gate before external search (`--approve-plan` / `require_plan_approval`); supports `{approved: true}` or inline edits synced back to `role`, `location`, and unlocked `currency` | [src/graph/nodes.py](src/graph/nodes.py), [src/schemas.py](src/schemas.py) |
| **Multi-Provider Jobs `@tool`** | `@tool def search_jobs(...)` queries **JobDataLake** primary and automatically fails over to **RapidAPI JSearch (`/search-v2`)** with backoff retries on `429`/`5xx`/timeouts into a normalized 12-key dict | [src/tools/jobs.py](src/tools/jobs.py) |
| **Capped Broaden Retry Loop** | Conditional router triggers `broaden_search_node` when unique postings `< 15` (capped at `MAX_RETRIES = 2`: Retry 1 drops seniority & sets `max_days_old >= 60`; Retry 2 widens country-wide & `max_days_old >= 90`) | [src/graph/routers.py](src/graph/routers.py), [src/graph/nodes.py](src/graph/nodes.py) |
| **Parallel `Send` Batch Extraction** | `dispatch_batches` shards large result sets (`>200` postings cleanly supported) into chunks of `BATCH_SIZE = 35` at `MAX_CONCURRENCY = 3`; failed/omitted IDs fall back per-posting to boundary regex | [src/graph/routers.py](src/graph/routers.py), [src/graph/nodes.py](src/graph/nodes.py) |
| **100% Deterministic Analytics** | Pure-Python two-stage dedupe (`(source, id)` + SHA-256 hash), hourly/monthly/annual salary normalization + INR-pivot FX, linear-interpolation `P25`/`Median`/`P75`, canonical DF skills (`125` aliases), recency buckets, confidence tags, and Markdown export | [src/analysis/dedupe.py](src/analysis/dedupe.py), [src/analysis/salary.py](src/analysis/salary.py), [src/analysis/skills.py](src/analysis/skills.py), [src/analysis/metrics.py](src/analysis/metrics.py), [src/analysis/renderer.py](src/analysis/renderer.py) |
| **Zero-Hallucination Brief Guardrails** | `write_brief_node` validates `MarketBrief` and deterministically overwrites counts, confidence pills, undisclosed-salary bands, empty skill recommendations on `0` postings, and any dropped insight dimensions | [src/graph/nodes.py](src/graph/nodes.py), [src/schemas.py](src/schemas.py) |
| **LLM Retries & Model Fallback** | `gemini-3.5-flash-lite` primary `.with_retry(stop_after_attempt=2).with_fallbacks([gemini-3.1-flash-lite])` across structured and tool-bound calls | [src/llm.py](src/llm.py), [src/config.py](src/config.py) |
| **Long-Term Memory (`InMemoryStore`)** | Stores user `currency` (auto-applied across threads) and capped MRU `recent_locations` (`<= 3` resolved markets) surfaced as inline Pause #1 hints without auto-filling missing locations | [src/graph/nodes.py](src/graph/nodes.py) |
| **CLI, FastAPI & 4-State Web UI** | Interactive CLI (`cli.py`), single-worker `asyncio.to_thread` FastAPI backend, React/TypeScript/Tailwind SPA with Light/Dark modes and `.md`/`.json` downloads | [cli.py](cli.py), [src/api/app.py](src/api/app.py), [frontend/](frontend/) |
| **Offline Tests & CI/CD** | 29-test hermetic `pytest` suite (zero live API keys) + test-gated GitHub Actions CI/CD, Render Docker config, and 10-min keep-alive ping | [tests/](tests/), [Dockerfile](Dockerfile), [render.yaml](render.yaml), [.github/workflows/](.github/workflows/) |

---

## Architecture & LangGraph `StateGraph`

The workflow strictly separates probabilistic LLM parsing/synthesis from deterministic data gathering and Python analytics (`route_clarity`, `route_plan_approval`, and `route_posting_count` are exact routers in [src/graph/routers.py](src/graph/routers.py)):

```mermaid
flowchart TD
    S(["START"]) --> IN["intake_node (Load Store currency and recent_locations)"]
    IN --> AC["assess_clarity_node (Surface recent_locations hints if unclear)"]
    AC --> RC{"route_clarity"}

    RC -- "is_clear is False" --> CL["clarify_node (HITL Pause 1 interrupt + Command resume)"]
    CL --> PS["plan_search_node (Generate SearchPlan and save resolved market)"]
    RC -- "is_clear is True" --> PS

    PS --> RP{"route_plan_approval"}
    RP -- "require_plan_approval is True" --> RV["review_plan_node (HITL Pause 2 interrupt + edit sync)"]
    RV --> FP["fetch_postings_node (Tool-bound search_jobs and 2-stage dedupe)"]
    RP -- "require_plan_approval is False" --> FP

    FP --> RPC{"route_posting_count"}
    RPC -- "count lt 15 and retry_count lt 2" --> BS["broaden_search_node (Widen title, location, max_days_old)"]
    BS --> FP
    RPC -- "count == 0 after retries" --> AM["aggregate_metrics_node (100pct deterministic Python analytics)"]
    RPC -- "Send batches of 35, max_concurrency 3" --> AB["analyze_batch_node (Parallel batch skills + regex fallback)"]
    AB --> AM

    AM --> WB["write_brief_node (MarketBrief + deterministic post-guardrails + Markdown)"]
    WB --> E(["END"])
```

---

## Confidence Thresholds & Analytical Methodology

All quantitative reporting and confidence ratings are computed deterministically in [src/analysis/metrics.py](src/analysis/metrics.py) using thresholds from [src/config.py](src/config.py):

| Analytical Dimension | `High` Confidence Criteria | `Medium` Confidence Criteria | `Low` Confidence Criteria |
| :--- | :--- | :--- | :--- |
| **Demand & Volume** | `>= 30` unique postings | `10` to `29` unique postings | `< 10` unique postings |
| **Compensation** | `>= 30` unique postings **AND** `>= 40.0%` salary disclosure | `>= 10` unique postings **AND** `>= 20.0%` salary disclosure | `< 10` postings **OR** `< 20.0%` salary disclosure |
| **Skills** | `>= 30` unique postings **AND** `>= 3` canonical skills | `>= 10` unique postings **AND** `>= 1` canonical skill | `< 10` postings **OR** `0` canonical skills |

- **Salary Normalization & Cross-Currency Conversion ([src/analysis/salary.py](src/analysis/salary.py)):** Computes `(salary_min + salary_max) / 2` (or single available bound), annualizes hourly (`x 2,080`) and monthly (`x 12`) rates—with currency-aware heuristics when providers omit `salary_period`—and converts across `INR`, `USD`, `GBP`, `EUR`, `CAD`, `AUD`, and `SGD` via `STATIC_FX_TO_INR` before calculating linear-interpolation `P25`, `Median`, and `P75` (safe down to `N = 1`). Every conversion/annualization decision is appended to `assumptions`.
- **Two-Stage Deduplication & Document-Frequency Skills ([src/analysis/dedupe.py](src/analysis/dedupe.py), [src/analysis/skills.py](src/analysis/skills.py)):** Drops empty rows, deduplicates by `(source, id)` and cross-source SHA-256 content hashes (`title|company|location`), merges 125+ lowercase skill aliases (e.g., `postgres`/`psql` -> `PostgreSQL`, `k8s` -> `Kubernetes`), counts each skill at most once per posting, and isolates prose false positives in regex fallbacks (e.g., excluding `.js` suffixes like `Node.js` from triggering `JavaScript`).
- **Zero-Hallucination Brief Grounding ([src/graph/nodes.py](src/graph/nodes.py), [src/analysis/renderer.py](src/analysis/renderer.py)):** After `.with_structured_output(MarketBrief)`, `write_brief_node` overwrites `posting_count`, `confidence`, `run_notes` counts, `recommended_salary_band` (when `disclosed_count == 0`), empty skill lists (when `skills == []`), and missing insight pillars before deterministic Markdown table rendering.

---

## Quickstart (< 2 Minutes Local Setup)

### Prerequisites
- **Python 3.12+** (tested on Python `3.12.3`)
- **Node.js 20+** (only required for running/building the React UI)

### 1. Install Backend Dependencies & Configure Environment
```bash
git clone https://github.com/AdityaRanganekar/talent-market-scout-agent.git
cd talent-market-scout-agent

python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env and add your GOOGLE_API_KEY, JOBDATALAKE_API_KEY, and RAPIDAPI_KEY
```

Environment variables defined in `.env.example`:
- `GOOGLE_API_KEY` — Gemini Developer API key (required for live LLM calls)
- `JOBDATALAKE_API_KEY` — Primary Jobs API key
- `RAPIDAPI_KEY` — JSearch via RapidAPI fallback key
- `PRIMARY_LLM_MODEL` (default: `gemini-3.5-flash-lite`), `FALLBACK_LLM_MODEL` (default: `gemini-3.1-flash-lite`)
- `FRONTEND_URL` (default: `http://localhost:5173`), `PORT` (default: `8000`)

### 2. Run Interactive CLI
```bash
# Clear request (zero HITL pauses) + export JSON and Markdown
python cli.py --request "Data Analyst, Bangalore" --save-prefix samples/local_run

# Ambiguous request with Pause #2 plan approval enabled + Store user profile
python cli.py --request "Engineer, Texas" --approve-plan --user-id recruiter_1 --currency USD
```
Supported CLI flags (`cli.py`): `--request`, `--user-id`, `--currency`, `--approve-plan`, `--thread-id`, `--save-prefix`.

### 3. Run FastAPI Backend & React Frontend
```bash
# Terminal 1 — Single-worker FastAPI server (preserves MemorySaver & InMemoryStore)
uvicorn src.api.app:app --reload --port 8000

# Terminal 2 — React + TypeScript SPA
cd frontend
npm install
npm run dev
```

### 4. Run Offline Test Suite (Zero API Keys Required) & Regenerate Samples
```bash
# 29 deterministic unit, HITL, parallel Send, API, and failover tests
env -u GOOGLE_API_KEY -u JOBDATALAKE_API_KEY -u RAPIDAPI_KEY pytest -v

# Regenerate & audit Deliverable #2 sample runs against live Render API (or --api-url http://localhost:8000)
python scripts/generate_samples.py
```

---

## Official Live Sample Runs (`samples/`)

Both artifacts in [samples/](samples/) were executed end-to-end against the live Render API via [scripts/generate_samples.py](scripts/generate_samples.py) and audited against `MarketBrief` schema and deterministic metric parity:

| Sample Artifact | Input Request | HITL Flow | Unique Postings (Provider) | Disclosed Salaries & Median | Confidence (`D / C / S`) | Top Skills & Employer | Outlook |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| [clear_run_data_analyst_bangalore.json](samples/clear_run_data_analyst_bangalore.json) / [.md](samples/clear_run_data_analyst_bangalore.md) | `"Data Analyst, Bangalore"` | `0` pauses (`questions_asked: []`) | `37` of `44` (`jobdatalake`) | `0` (`Undisclosed`) | `High / Low / High` | SQL (`54.1%`), Power BI (`29.7%`), Python (`29.7%`); Citigroup (`8`) | `Competitive` |
| [ambiguous_run_engineer_texas.json](samples/ambiguous_run_engineer_texas.json) / [.md](samples/ambiguous_run_engineer_texas.md) | `"Engineer, Texas"` -> `"Software Engineer in Austin, Texas"` | Pause #1 (`2` clarifying questions) | `56` of `60` (`jobdatalake`) | `35`, Median `160000 USD` (`P25 149000`–`P75 185500`) | `High / High / High` | Python (`66.1%`), Backend (`53.6%`), C++ (`37.5%`); AMD (`10`) | `Competitive` |

---

## Repository Structure

```text
talent-market-scout-agent/
├── cli.py                       # Interactive CLI supporting Pause #1, Pause #2, and file exports
├── Dockerfile                   # python:3.12-slim single-worker Render container (--workers 1)
├── render.yaml                  # Render web service configuration
├── requirements.txt             # Top-level backend dependencies
├── WRITEUP.md                   # 1-page architectural & engineering write-up
├── .github/workflows/
│   ├── ci_cd.yml                # Test-gated CI/CD (offline pytest + Vite build -> Render deploy)
│   └── keep_alive.yml           # 10-minute /health ping preventing free-tier sleep
├── src/
│   ├── config.py                # Thresholds, FX pivot table, timeouts, model defaults, env getters
│   ├── state.py                 # ScoutState and BatchState TypedDict contracts
│   ├── schemas.py               # Strict Pydantic v2 structured I/O models
│   ├── llm.py                   # Gemini primary/fallback LLM factory with retries
│   ├── tools/jobs.py            # @tool search_jobs (JobDataLake primary + JSearch fallback)
│   ├── analysis/                # dedupe.py, salary.py, skills.py, metrics.py, renderer.py
│   ├── graph/                   # nodes.py, routers.py, workflow.py
│   └── api/app.py               # FastAPI service wrapping LangGraph via asyncio.to_thread
├── frontend/src/                # React 18 + TypeScript + Tailwind 4-state UI + API client
├── scripts/generate_samples.py  # Live Render runner & MarketBrief traceability auditor
├── samples/                     # Official live JSON + Markdown market briefs
└── tests/                       # 29 offline hermetic pytest tests
```

---

## Known Limitations & Trade-Offs

- **Process-Local State (`MemorySaver` + `InMemoryStore`):** Deploying with `--workers 1` and `numInstances: 1` avoids split-brain checkpoints across workers, but active interrupted `thread_id`s and stored user preferences (`currency`, `recent_locations`) reset when the container restarts. Horizontal scaling requires swapping in Postgres checkpointers/stores.
- **Static FX Pivot & Missing Pay-Period Heuristics:** Compensation conversion uses a static 7-currency INR-pivot table (`STATIC_FX_TO_INR`) rather than live FX rates, and applies threshold heuristics when a provider omits `salary_period`—every applied rule is disclosed explicitly in `assumptions`.
- **Upstream Provider Disclosure & Snippets:** Some regional markets (such as Bangalore in the official clear sample) have `0%` salary disclosure in primary JobDataLake results, and some list rows omit prose descriptions, requiring synthetic metadata assembly (`_build_jdl_description`) and capped `600`-char batch snippets to fit free-tier token budgets.
- **Free-Tier Cold Starts & Rate Limits:** Render free instances sleep on idle (mitigated by `keep_alive.yml`), and Gemini free-tier quotas (`15 RPM` per model bucket) govern `BATCH_SIZE = 35` and `MAX_CONCURRENCY = 3`.
