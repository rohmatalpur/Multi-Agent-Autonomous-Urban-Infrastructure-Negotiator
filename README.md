# AUIN — Adaptive Urban Infrastructure Negotiator

A multi-agent AI system for autonomous city infrastructure resource allocation during emergencies. Domain-specific AI agents representing different city zones negotiate in real time over shared resources (power feeds, ambulances, traffic signals, flood barriers, etc.), mediated by an LLM-powered negotiation agent and backed by a persistent long-term memory store.

---

## Table of Contents

- [System Architecture](#system-architecture)
- [File Structure](#file-structure)
- [Tech Stack](#tech-stack)
- [Features](#features)
- [Running with Docker](#running-with-docker)
- [Environment Variables](#environment-variables)
- [Built-in Scenarios](#built-in-scenarios)
- [API Mode](#api-mode)

---

## System Architecture

### Execution Flow

```
User Input (terminal or API)
        |
        v
 +-----------------+
 | event_ingestion |  — Parse raw alert text into structured events
 +-----------------+
        |
        | (out-of-domain?) ----> out_of_domain_handler ----> END
        v
 +------------------+
 | conflict_detector|  — Identify affected agents + zones; auto-decline
 +------------------+    leased resources (populates declined_bids)
        |
        v
 +----------------------+
 | lease_registry_loader|  — Sync active leases into in-memory registry;
 +----------------------+    evict expired leases
        |
        | Send() fan-out (parallel)
        |
   -----+-----+--------+----------+----------+
   |          |        |          |          |
   v          v        v          v          v
power_grid  traffic  emergency  events_mgmt  weather
 (zone_a)  (zone_b)  (zone_c)   (zone_d)  (zone_e)
   |          |        |          |          |
   +----------+--------+----------+----------+
        |
        | (bids accumulated via operator.add)
        v
 +--------------------+
 | negotiation_agent  |  — Score bids (urgency/deprivation/vulnerability/
 +--------------------+    precedent), attempt consensus, propose compromise
        |
        | escalation_required?
        |     YES ---------> +------------------+
        |                    | human_escalation |  — interrupt(); print brief
        |                    +------------------+    in terminal; await input()
        |                           |
        |                    +------------------------+
        |                    | apply_operator_decision|  — LLM parses operator
        |                    +------------------------+    text into allocations
        |     NO <-----------/
        v
 +-----------------+
 | resolution_writer|  — Write final ResourceLease records; mark expired
 +-----------------+
        |
        v
 +------------------+
 | ltm_writer_agent |  — Persist outcome to PostgreSQL+pgvector:
 +------------------+    zone profiles, reputation, postmortems, embeddings
        |
        v
       END
        |
        v
 Console Summary Printed
```

### Agent Architecture (create_react_agent)

Each agent is built using LangGraph's `create_react_agent` with a system prompt and a set of closure-based tools. Agents reason independently about whether to bid for resources based on the event context.

```
Domain Agent (x5)                 Negotiation Agent           LTM Writer Agent
+--------------------+           +--------------------+       +--------------------+
| System prompt with |           | Conflict detection |       | Summarize outcome  |
| zone context       |           | Bid scoring        |       | Update zone ledger |
|                    |           | Consensus attempt  |       | Update reputation  |
| Tools:             |           | Compromise proposal|       | Write to pgvector  |
|  retrieve_zone_mem |           | Escalation trigger |       | Write postmortem   |
|  check_rbac_perms  |           | Final allocation   |       +--------------------+
|  check_active_lease|           +--------------------+
|  submit_bid        |
+--------------------+
```

### Bid Scoring Formula

```
composite = urgency(0.35) + deprivation(0.25) + vulnerability(0.25) + precedent(0.15)

deprivation = (days_since_grant/30 * 0.5)
            + (denial_streak/10  * 0.3)
            + (denials_90d/total * 0.2)

deprivation >= 0.8  →  near-automatic priority (historically underserved zones)
```

### Human Escalation Flow

```
negotiation_agent detects deadlock
        |
        v
human_escalation_node
  - Calls interrupt() — graph pauses
  - Prints deadlocked resources + bid scores to terminal
        |
        v
Operator types decision in terminal
  e.g. "Grant backup_feed_5 to emergency. Give substation_3 to power_grid."
        |
        v
apply_operator_decision_node
  - LLM parses decision with structured output → {resource: agent} map
  - Applies allocations to resolution
        |
        v
resolution_writer_node  →  ltm_writer_agent_node  →  END
```

---

## File Structure

```
urban-infra-negotiator/
|
|-- main.py                         # Entry point — interactive loop + API launcher
|-- Dockerfile                      # App image (python:3.11-slim)
|-- docker-compose.yml              # Orchestrates app + postgres containers
|-- docker-entrypoint.sh            # Runs migrations, seeds DB, starts app
|-- requirements.txt
|-- pyproject.toml
|-- .env.example                    # Template — copy to .env and fill in keys
|-- .dockerignore
|-- .gitignore
|
|-- config/
|   |-- settings.py                 # Pydantic settings (loads .env)
|   |-- scoring_weights.py          # Bid scoring weight constants
|   |-- zone_agent_map.py           # Zone-to-agent-ID mapping
|   `-- logging_config.py           # structlog configuration
|
|-- state/
|   |-- orchestrator_state.py       # OrchestratorState TypedDict
|   |-- negotiation_state.py        # NegotiationState TypedDict
|   `-- models.py                   # ResourceLease, make_lease(), is_lease_expired()
|
|-- orchestrator/
|   |-- graph.py                    # Build + compile top-level StateGraph
|   |-- routing.py                  # Conditional edge functions (fan_out, route_after_*)
|   `-- nodes/
|       |-- event_ingestion.py      # Parse raw text into structured events
|       |-- conflict_detector.py    # Detect affected agents; auto-decline leased resources
|       |-- lease_loader.py         # Sync active_leases into in-memory registry
|       |-- out_of_domain.py        # Handle events outside city infrastructure scope
|       |-- human_escalation.py     # interrupt() + LLM-based operator decision parser
|       `-- resolution_writer.py    # Write final lease records to state
|
|-- agents/
|   |-- domain/
|   |   |-- domain_agent.py         # build_domain_agent() + run_domain_agent()
|   |   `-- tools.py                # Closure-based tool factories for domain agents
|   |
|   |-- negotiation/
|   |   |-- negotiation_agent.py    # build_negotiation_agent() + run_negotiation_agent()
|   |   |-- tools.py                # Negotiation tools (scoring, consensus, compromise, etc.)
|   |   |-- context.py              # Module-level context store for large state
|   |   |-- bid_scoring.py          # Composite score calculation
|   |   |-- compromise.py           # Resource-split and compromise logic
|   |   `-- deadlock.py             # Deadlock detection + escalation brief generation
|   |
|   `-- ltm_writer/
|       |-- ltm_writer_agent.py     # build_ltm_writer_agent() + run_ltm_writer_agent()
|       |-- tools.py                # LTM persistence tools
|       `-- outcome_summarizer.py   # Outcome text summarization for DB records
|
|-- memory/
|   |-- ltm_store.py                # PostgreSQL LTM read/write (pgvector queries)
|   |-- lease_registry.py           # In-memory lease registry (module-level singleton)
|   |-- checkpointers.py            # MemorySaver per-agent + orchestrator checkpointers
|   |-- deprivation.py              # Deprivation score calculation from DB history
|   |-- schemas.py                  # Pydantic models for DB record types
|   `-- seed_data.py                # In-memory seed data for LTM bootstrap
|
|-- tools/
|   |-- registry.py                 # Tool registry — per-agent tool bundles
|   |-- base.py                     # Shared tool base class / mock mode toggle
|   |-- power_tools.py              # Sensor/API tools for power grid agent
|   |-- traffic_tools.py            # Sensor/API tools for traffic agent
|   |-- emergency_tools.py          # Sensor/API tools for emergency agent
|   |-- weather_tools.py            # Sensor/API tools for weather agent
|   |-- mediator_tools.py           # Resource availability checker (lease-aware)
|   `-- ltm_tools.py                # LangChain @tool wrappers for LTM reads
|
|-- rbac/
|   |-- policy.py                   # Resource access permission rules per agent
|   `-- guards.py                   # RBAC enforcement decorators
|
|-- db/
|   |-- connection.py               # psycopg2 connection pool
|   |-- init/
|   |   `-- 01_extensions.sql       # CREATE EXTENSION vector (runs on first postgres start)
|   |-- migrations/
|   |   |-- 001_create_zone_profiles.sql
|   |   |-- 002_create_zone_history.sql
|   |   |-- 003_create_negotiation_outcomes.sql
|   |   |-- 004_create_disaster_calendar.sql
|   |   |-- 005_create_human_overrides.sql
|   |   |-- 006_create_incident_postmortems.sql
|   |   `-- 007_create_agent_reputation.sql
|   `-- seed/
|       |-- seed_zones.sql
|       `-- city_data.json
|
|-- api/
|   |-- app.py                      # FastAPI application factory
|   |-- middleware/
|   |   `-- auth.py                 # API key auth middleware
|   `-- routes/
|       |-- events.py               # POST /events — submit an event via API
|       |-- negotiations.py         # GET /negotiations — query past outcomes
|       `-- operator.py             # POST /operator/decision — submit human decision
|
|-- scripts/
|   |-- run_migrations.py           # Apply all SQL migrations in order
|   `-- seed_database.py            # Seed zone profiles + disaster calendar
|
|-- evals/
|   |-- scenarios.json              # Evaluation scenario definitions
|   |-- evaluators.py               # Scoring evaluators for agent behaviour
|   `-- run_evals.py                # Evaluation runner
|
`-- tests/
    |-- conftest.py
    |-- unit/                       # Unit tests (scoring, RBAC, deprivation, mocks)
    |-- integration/                # Integration tests (negotiation, orchestrator)
    `-- e2e/                        # End-to-end full scenario tests
```

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Agent framework | LangGraph 0.2.28+ (`create_react_agent`, `StateGraph`, `interrupt()`, `Send()`) |
| LLM | GPT-4o via LangChain OpenAI (`langchain-openai`) |
| Embeddings | `text-embedding-3-small` (OpenAI) |
| Orchestration | LangGraph `StateGraph` with `MemorySaver` checkpointer |
| Long-term memory | PostgreSQL 16 + pgvector extension |
| DB driver | psycopg2-binary, pgvector Python client |
| ORM / migrations | SQLAlchemy 2.0 + Alembic + raw SQL migration scripts |
| API server | FastAPI + Uvicorn |
| Configuration | Pydantic Settings + python-dotenv |
| Logging | structlog (structured JSON logs) |
| Observability | LangSmith tracing (`LANGCHAIN_TRACING_V2=true`) |
| Containerisation | Docker + Docker Compose (pgvector/pgvector:pg16 image) |
| Testing | pytest, pytest-asyncio, pytest-mock, pytest-cov |
| Linting / formatting | Ruff, Black, isort, mypy |
| Language | Python 3.11+ |

---

## Features

### Multi-Agent Resource Negotiation
Five domain agents (power grid, traffic, emergency, events management, weather) each represent a city zone. They independently assess incoming events, query sensor data and long-term memory, and bid only when their domain is genuinely affected.

### Composite Bid Scoring
Every bid is scored on four axes — urgency, deprivation, vulnerability, and precedent — combined into a weighted composite score. Zones with a long history of resource denial receive elevated deprivation scores, implementing equity-aware allocation (ORD-2021-017 compliance).

### Lease-Enforced Resource Allocation
All allocated resources are backed by time-bounded `ResourceLease` records. The lease registry runs in memory (module-level singleton) and is synced before each negotiation round. Bids for already-leased resources are automatically declined with a reason, shown in the console as `AUTO-DECLINED`.

### Consensus and Compromise
The negotiation agent first attempts consensus (uncontested resources are granted immediately). For contested resources it proposes time-sharing or partial allocation splits before escalating.

### Human-in-the-Loop Escalation
When automated resolution fails (deadlock after max rounds), the graph pauses via `interrupt()`. The operator sees a formatted brief with deadlocked resources and bid scores in the terminal, types a plain-English decision, and the system uses an LLM with structured output to parse the decision and resume the graph.

### Long-Term Memory (PostgreSQL + pgvector)
Six record types are persisted across negotiations:
- `CityZoneProfile` — zone characteristics and demographics
- `ZoneResourceHistory` — per-zone grant/denial history
- `NegotiationOutcome` — full outcome with embeddings for similarity search
- `DisasterCalendar` — historical incident data
- `HumanOverrideDecision` — logged operator interventions
- `IncidentPostmortem` — post-event analysis

### RBAC (Role-Based Access Control)
Each agent has a defined set of resources it is authorised to request. Bids for unauthorised resources are blocked at the tool level before scoring.

### API Mode
The system exposes a FastAPI server (`--api` flag or `docker compose run --rm app --api`) for programmatic integration. Routes: `POST /events`, `GET /negotiations`, `POST /operator/decision`.

### Observability
All runs are traced to LangSmith automatically when `LANGCHAIN_TRACING_V2=true`. Structured JSON logs are written to `logs/auin.log`.

---

## Running with Docker

### Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) installed and running
- An `.env` file in the project root (see [Environment Variables](#environment-variables))

### 1. Clone the repository

```bash
git clone https://git@github.com/rohmatalpur/Multi-Agent-Autonomous-Urban-Infrastructure-Negotiator.git
cd urban-infra-negotiator
```

### 2. Create your `.env` file

```bash
cp .env.example .env
```

Open `.env` and fill in your real values:

```env
OPENAI_API_KEY=sk-...your-openai-key...

LANGCHAIN_TRACING_V2=true
LANGCHAIN_API_KEY=lsv2_...your-langsmith-key...
LANGCHAIN_PROJECT=auin-urban-negotiator
LANGCHAIN_ENDPOINT=https://api.smith.langchain.com

POSTGRES_URL=postgresql://auin_user:auin123@localhost:5432/auin_db
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_DB=auin_db
POSTGRES_USER=auin_user
POSTGRES_PASSWORD=auin123

LLM_MODEL=gpt-4o
LLM_TEMPERATURE=0.1
LLM_MAX_TOKENS=4096
EMBEDDING_MODEL=text-embedding-3-small

APP_ENV=development
LOG_LEVEL=INFO
API_HOST=0.0.0.0
API_PORT=8000

SECRET_KEY=your-secret-key-here
```

> The `.env` file is never copied into the Docker image. It is injected at container startup by Docker Compose via `env_file: .env`.

### 3. Interactive console mode (recommended for simulation)

```bash
docker compose run --rm app
```

This will:
1. Start a PostgreSQL container with pgvector
2. Build the app image
3. Run database migrations
4. Seed zone profiles and disaster calendar
5. Launch the interactive simulation loop in your terminal

You will see a prompt:

```
  AUIN — Adaptive Urban Infrastructure Negotiator
  Interactive Simulation Mode

  Built-in scenarios you can type:
  storm      — MULTI-INCIDENT ALERT — 14:35 UTC: ...
  outage     — Major power outage in Zone Alpha ...
  coastal    — Coastal storm surge warning ...
  accident   — Multi-vehicle accident on Zone Beta ...

  Type a scenario name OR paste any custom event description.
  Type 'quit' or 'exit' to stop.

  [1] Enter scenario (or 'quit'):
```

Type a scenario name (e.g. `storm`) or paste any custom event description and press Enter.

### 4. Run a named scenario directly

```bash
docker compose run --rm app --scenario storm
docker compose run --rm app --scenario outage
docker compose run --rm app --scenario coastal
docker compose run --rm app --scenario accident
```

### 5. Run a custom event

```bash
docker compose run --rm app --event "Transformer explosion in Zone Alpha. 30,000 residents without power. Hospital on backup generators."
```

### 6. API server mode

```bash
docker compose up
```

This starts both containers in the background and exposes the FastAPI server at `http://localhost:8000`.

API endpoints:
- `POST /events` — submit a new infrastructure event
- `GET /negotiations` — list past negotiation outcomes
- `POST /operator/decision` — submit a human override decision

Interactive API docs: `http://localhost:8000/docs`

### 7. Stop and clean up

```bash
# Stop containers (keeps postgres data volume)
docker compose down

# Stop and delete all data (full reset)
docker compose down -v
```

### Docker architecture

```
docker-compose.yml
|
|-- postgres (pgvector/pgvector:pg16)
|     port: 5432
|     volume: postgres_data (persistent)
|     init: db/init/01_extensions.sql  (enables pgvector on first start)
|     healthcheck: pg_isready
|
`-- app (python:3.11-slim, built from Dockerfile)
      port: 8000 (API mode only)
      env_file: .env  (secrets injected at runtime, not baked into image)
      depends_on: postgres (waits for healthcheck to pass)
      entrypoint: docker-entrypoint.sh
        1. python scripts/run_migrations.py
        2. python scripts/seed_database.py
        3. python main.py [args]
```

---

## Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `OPENAI_API_KEY` | Yes | OpenAI API key for GPT-4o and embeddings |
| `LANGCHAIN_API_KEY` | No | LangSmith API key for tracing |
| `LANGCHAIN_TRACING_V2` | No | Set `true` to enable LangSmith traces |
| `LANGCHAIN_PROJECT` | No | LangSmith project name |
| `POSTGRES_URL` | Yes | Full PostgreSQL connection URL |
| `POSTGRES_PASSWORD` | Yes | PostgreSQL password |
| `LLM_MODEL` | No | Model name (default: `gpt-4o`) |
| `LLM_TEMPERATURE` | No | LLM temperature (default: `0.1`) |
| `SECRET_KEY` | No | Secret key for API auth |
| `APP_ENV` | No | `development` or `production` |
| `LOG_LEVEL` | No | `DEBUG`, `INFO`, `WARNING` (default: `INFO`) |

---

## Domain Agents and Resources

### The Five Domain Agents

Each agent governs a city zone and bids for resources only when an incoming event genuinely affects their domain.

| Agent ID | Zone | Responds To | Max Priority Score | Override Rights |
|----------|------|-------------|-------------------|-----------------|
| `power_grid` | Power grid zone | outage, surge, weather, maintenance | 0.75 | None |
| `traffic` | Traffic zone | accident, gathering, weather, maintenance | 0.70 | None |
| `emergency` | Emergency zone | accident, outage, weather, gathering | 1.00 (full) | Can override power_grid, traffic |
| `events_mgmt` | Events zone | gathering | 0.65 | None |
| `weather` | Weather zone | weather, maintenance | 0.72 | Can override traffic (on critical risk) |

> `emergency` has `allowed_resources = ALL` — it can request any resource in a crisis. All other agents are RBAC-restricted to their own resource categories.

---

### Resources Per Agent

Resources marked **[SHARED]** appear in multiple agents' allowed lists and cause real conflicts when two or more agents bid simultaneously.

#### power_grid
| Resource ID | Notes |
|-------------|-------|
| `substation_1` | Exclusive |
| `substation_2` | Exclusive |
| `substation_3` | **[SHARED]** with emergency |
| `backup_feed_4` | **[SHARED]** with emergency |
| `backup_feed_5` | **[SHARED]** with emergency |

#### traffic
| Resource ID | Notes |
|-------------|-------|
| `intersection_A7` | Exclusive |
| `intersection_B3` | Exclusive |
| `ramp_meter_B2` | Exclusive |
| `signal_group_A7` | **[SHARED]** with events_mgmt |
| `traffic_management_01` | **[SHARED]** with events_mgmt, emergency |
| `backup_power_02` | **[SHARED]** with events_mgmt, emergency |

#### emergency
| Resource ID | Notes |
|-------------|-------|
| `ambulance_01` | Exclusive |
| `ambulance_02` | Exclusive |
| `medical_team_01` | Exclusive |
| `backup_feed_4` | **[SHARED]** with power_grid |
| `backup_feed_5` | **[SHARED]** with power_grid |
| `backup_power_02` | **[SHARED]** with traffic, events_mgmt |
| `substation_3` | **[SHARED]** with power_grid |
| `flood_barrier_03` | **[SHARED]** with weather |
| `flood_barrier_05` | **[SHARED]** with weather |
| `drainage_pump_03` | **[SHARED]** with weather |
| `traffic_management_01` | **[SHARED]** with traffic, events_mgmt |

#### events_mgmt
| Resource ID | Notes |
|-------------|-------|
| `crowd_zone_D1` | Exclusive |
| `parking_feed_D2` | Exclusive |
| `signal_group_A7` | **[SHARED]** with traffic |
| `traffic_management_01` | **[SHARED]** with traffic, emergency |
| `backup_power_02` | **[SHARED]** with traffic, emergency |

#### weather
| Resource ID | Notes |
|-------------|-------|
| `drainage_pump_01` | Exclusive |
| `drainage_pump_02` | Exclusive |
| `drainage_pump_03` | **[SHARED]** with emergency |
| `flood_barrier_03` | **[SHARED]** with emergency |
| `flood_barrier_04` | Exclusive |
| `flood_barrier_05` | **[SHARED]** with emergency |
| `backup_routing_01` | Exclusive |

---

### What Triggers Each Agent

An agent bids only when it reads the event and decides it has genuine domain impact. Below is a rough guide to which keywords activate which agents:

| Keywords in your input | Agents likely activated |
|------------------------|------------------------|
| power outage, blackout, substation, backup feed, hospital power | power_grid, emergency |
| flood, storm surge, drainage, flood barrier | weather, emergency |
| road accident, highway, vehicle collision, rerouting | traffic, emergency |
| stadium, concert, crowd, parking, large gathering | events_mgmt, traffic |
| thunderstorm, hurricane, heavy rain (+ casualties) | weather, emergency, power_grid |
| multi-incident (storm + event + accident) | all five agents |

---

## Built-in Scenarios

| Name | Description |
|------|-------------|
| `storm` | Multi-incident: Category 3 thunderstorm across zones, stadium event in Zone Delta, road accident on Highway 7 |
| `outage` | Major power outage in Zone Alpha affecting 45,000 residents; hospital on backup generators |
| `coastal` | Coastal storm surge in Zone Epsilon; drainage pumps at 80% capacity; flood barrier deployment required |
| `accident` | Multi-vehicle accident on Zone Beta interchange; emergency services and traffic rerouting needed |

You can also type any free-form event description at the prompt.

---

## Suggested Test Inputs

The inputs below are designed to exercise specific system behaviours. Paste them verbatim at the simulation prompt or pass via `--event`.

---

### Single-agent, no conflict
**What to expect:** One agent bids, uncontested allocation, no escalation.

```
Minor substation fault in the power grid zone. Substation_1 is offline for scheduled maintenance. No casualties, low urgency.
```
```
Light traffic congestion on intersection_A7 due to a street market. Signal retiming required.
```

---

### Two-agent conflict over a shared resource
**What to expect:** `power_grid` and `emergency` both bid for `backup_feed_5` or `substation_3`. Negotiation agent scores both and allocates to the higher scorer (or proposes a time-share).

```
Riverside General Hospital reports backup generators running low. Power feed to Zone Alpha hospital wing is at 12% capacity. Substation_3 is the only available fallback. Power grid zone also needs substation_3 for residential load balancing.
```

---

### Three-agent conflict — traffic + events_mgmt + emergency
**What to expect:** All three agents bid for `traffic_management_01` and `backup_power_02`. Negotiation agent attempts compromise; if scores are too close it escalates to you.

```
A sold-out stadium concert (55,000 attendees) is underway in Zone Delta. Simultaneously a multi-vehicle pile-up on the main arterial road near the stadium requires ambulance access and full traffic rerouting. Signal group A7 and traffic management system needed urgently by three teams.
```

---

### Flood + casualty — weather vs emergency conflict
**What to expect:** `weather` bids for flood barriers and drainage pumps; `emergency` also needs flood_barrier_05 and drainage_pump_03 for rescue operations. Classic shared-resource conflict.

```
Storm surge warning — Zone Epsilon coastal areas flooding. Drainage pumps at 90% capacity. Two residential areas cut off. Search and rescue teams need flood_barrier_05 deployed for safe access. Weather system also needs flood_barrier_03 and drainage_pump_03 immediately.
```

---

### Human escalation trigger (deadlock)
**What to expect:** The negotiation agent cannot resolve the deadlock after max rounds and calls `escalate_to_human`. You will be shown bid scores and asked to type your decision.

Suggested decision format after escalation prompt:
```
Grant backup_feed_5 to emergency. Give substation_3 to power_grid.
```

Input to trigger escalation:
```
Critical multi-failure: Zone Alpha power grid down, hospital on 8% battery backup, fire reported near substation_3. Emergency services and power grid both claim backup_feed_5 and substation_3 are essential. Neither can yield. Human decision required.
```

---

### Out-of-domain event (system declines gracefully)
**What to expect:** The system detects the event is outside city infrastructure scope and returns a polite out-of-domain response without running any agents.

```
A software company in Zone Alpha is planning to migrate its database to the cloud next Tuesday. Can you help schedule the migration window?
```
```
What is the weather forecast for next weekend?
```

---

### Leased resource auto-decline
**What to expect:** If a resource was granted in a previous round (lease still active), a new bid for it will be auto-declined and shown in the console under `AUTO-DECLINED (resource already leased)` without going through full negotiation.

Run `outage` first (which grants `backup_feed_5`), then immediately run:
```
Hospital power emergency — need backup_feed_5 immediately.
```

---

### Equity / deprivation scoring
**What to expect:** A zone that has been repeatedly denied in previous rounds accumulates a high deprivation score (0.8+) and receives near-automatic priority over zones with a clean history.

Run the `outage` scenario three times in a row (denying Zone Alpha each time), then run:
```
Zone Alpha power failure again — 50,000 residents affected. Critical care ward on emergency power.
```

---

## API Mode

Start the server:

```bash
docker compose up
# or locally:
python main.py --api
```

Submit an event:

```bash
curl -X POST http://localhost:8000/events \
  -H "Content-Type: application/json" \
  -d '{"raw_event": "Major flooding in Zone Epsilon. Drainage capacity exceeded."}'
```

Interactive docs: `http://localhost:8000/docs`

Start the server:

```bash
docker compose up
# or locally:
python main.py --api
```

Submit an event:

```bash
curl -X POST http://localhost:8000/events \
  -H "Content-Type: application/json" \
  -d '{"raw_event": "Major flooding in Zone Epsilon. Drainage capacity exceeded."}'
```

Interactive docs: `http://localhost:8000/docs`
