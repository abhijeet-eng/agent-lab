# agent-replay-lab

Local-first enterprise prototype for replayable autonomous agent workflows in semiconductor/factory operations.

```mermaid
flowchart TD
  A["User yield/lot/factory question"] --> B["Intent canonicalizer"]
  B --> C["pgvector workflow similarity search"]
  C --> D{"Replay decision"}
  D -- "similar template" --> E["Bind new parameters"]
  E --> F["Temporal durable workflow replay"]
  D -- "no template" --> G["OpenAI/Ollama planning agent"]
  G --> H["Store workflow template memory"]
  H --> F
  F --> I["Deterministic fab tools"]
  I --> J["Graphiti-compatible memory"]
  I --> K["Audit history + metrics + traces"]
  K --> L["FastAPI response"]
```

## What It Does

`agent-replay-lab` is not a chatbot. It is a local operational AI runtime that canonicalizes a factory investigation request, searches for a reusable workflow template, and either replays that workflow deterministically or plans a new one and stores it for later reuse.

The demo workflow analyzes yield excursions for a tool over a time range using deterministic mocked fab tools:

- `get_lot_data`
- `get_yield_data`
- `get_tool_telemetry`
- `get_maintenance_events`
- `detect_excursion`
- `correlate_signals`
- `recommend_actions`
- `summarize_findings`

LLM calls are kept outside deterministic Temporal workflow code. The workflow code only executes activities.

Reliability posture:

- `/ask` is async by default and creates a durable run.
- `/ask?wait=true` keeps the old sync demo behavior.
- Production mode fails closed when required dependencies are unavailable.
- Replay requires an active approved workflow template plus a replay contract match.
- Tool calls validate versioned input/output contracts.
- Final results include quality reports and evidence citations.

## Local Setup

```bash
cd agent-replay-lab
cp .env.example .env
docker compose up --build
```

Services:

- API: `http://localhost:8000`
- React operations console: `http://localhost:8000/ui` or `http://localhost:8000/react`
- Legacy static console: `http://localhost:8000/ui-static`
- Temporal UI: `http://localhost:8080`
- Prometheus: `http://localhost:9090`
- Postgres + pgvector: `localhost:5432`
- Redis: `localhost:6379`

## Environment Variables

Important settings in `.env`:

```bash
API_KEY=dev-api-key
APP_ENV=local
STRICT_RUNTIME=false
ALLOW_DIRECT_EXECUTOR_FALLBACK=true
AUTO_APPROVE_LOCAL_WORKFLOWS=true
LLM_PROVIDER=openai
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4.1-mini
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5-coder:14b
REPLAY_SIMILARITY_THRESHOLD=0.82
```

If no OpenAI key is configured, the prototype uses deterministic local planning so the full replay path still works.

## OpenAI Mode

```bash
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-4.1-mini
```

The provider requests structured JSON only, retries malformed outputs, and does not persist chain-of-thought.

## Ollama Mode

Install Ollama from [ollama.com](https://ollama.com), then run:

```bash
ollama serve
ollama pull qwen2.5-coder:14b
```

Set:

```bash
LLM_PROVIDER=ollama
OLLAMA_BASE_URL=http://host.docker.internal:11434
OLLAMA_MODEL=qwen2.5-coder:14b
```

If Ollama is unavailable, the API returns a meaningful provider error instead of hanging.

## Demo Replay Scenario

You can run this from the React operations console at `http://localhost:8000/react`, or use curl.

Async request creates a durable run and returns immediately:

```bash
curl -s http://localhost:8000/ask \
  -H "content-type: application/json" \
  -H "x-api-key: dev-api-key" \
  -d '{"query":"Analyze yield excursion for tool T123 for last 24 hours","user_id":"demo-user"}'
```

Expected: `202 Accepted` with `request_id`, `status_url`, and `stream_url`.

Poll the durable run:

```bash
curl -s http://localhost:8000/runs/<request_id> -H "x-api-key: dev-api-key"
```

Stream persisted run events:

```bash
curl -N http://localhost:8000/runs/<request_id>/events -H "x-api-key: dev-api-key"
```

Use sync demo mode when you want the full response inline. First request plans and stores a workflow:

```bash
curl -s "http://localhost:8000/ask?wait=true" \
  -H "content-type: application/json" \
  -H "x-api-key: dev-api-key" \
  -d '{"query":"Analyze yield excursion for tool T123 for last 24 hours","user_id":"demo-user"}'
```

Expected: `"mode":"planned"`.

Second request reuses the stored template and skips planning:

```bash
curl -s "http://localhost:8000/ask?wait=true" \
  -H "content-type: application/json" \
  -H "x-api-key: dev-api-key" \
  -d '{"query":"Analyze yield excursion for tool T456 for last 7 days","user_id":"demo-user"}'
```

Expected: `"mode":"replayed"`.

List templates:

```bash
curl -s http://localhost:8000/workflows -H "x-api-key: dev-api-key"
```

Approve a workflow for replay:

```bash
curl -s http://localhost:8000/workflows/<workflow_id>/approve \
  -H "content-type: application/json" \
  -H "x-api-key: dev-api-key" \
  -H "x-user-role: approver" \
  -H "x-user-id: yield-lead" \
  -d '{"review_notes":"Reviewed contract, tools, and evidence policy."}'
```

## Schedules

Create a recurring Temporal schedule, for example a 30-minute high-risk tool health check:

```bash
curl -s http://localhost:8000/schedule \
  -H "content-type: application/json" \
  -H "x-api-key: dev-api-key" \
  -d '{"schedule_id":"high-risk-tool-health","every_minutes":30,"query":"Analyze yield excursion for tool T123 for last 24 hours"}'
```

Open Temporal UI at `http://localhost:8080` to inspect workflow executions and schedules.

## React Operations Console

Open:

```bash
http://localhost:8000/ui
```

The console lets you:

- Run yield/factory investigation questions.
- Use a ChatGPT-style investigation console with live backend execution events.
- Trigger the planned-to-replayed demo.
- View recent executions, mode, workflow ID, bound parameters, similarity score, and summaries.
- Inspect per-query artifacts: canonical intent, replay decision, generated/reused workflow, activity inputs/outputs, memory writes, audit events, and cache state.
- Inspect reusable workflow templates.
- Approve or deprecate workflow templates.
- Inspect durable run records and replayable run events.
- Inspect answer quality reports and evidence citations.
- Create recurring schedules.
- Monitor runtime config, LLM provider, readiness, cache/planner/replay metrics.
- Inspect operational memory entities and relationships.
- Inspect audit events.
- Jump to `/metrics`, `/ready`, and `/docs`.

The default API key is `dev-api-key`, matching `.env`.

For frontend development:

```bash
cd ui-react
npm install
npm run dev
```

The Vite dev server proxies API requests to `http://127.0.0.1:8000`.

## Local MCP Tool Server

The repo includes a minimal stdio MCP server with deterministic fab tools:

- `get_lot_data`
- `get_yield_data`
- `get_tool_telemetry`
- `get_maintenance_events`
- `detect_excursion`
- `correlate_signals`
- `recommend_actions`
- `summarize_findings`
- `run_yield_excursion_workflow`

Run it directly:

```bash
python -m app.mcp.server
```

Example MCP client config:

```json
{
  "mcpServers": {
    "agent-replay-lab": {
      "command": "python",
      "args": ["-m", "app.mcp.server"],
      "cwd": "C:/Users/abhij/projects/agent-wf/agent-replay-lab"
    }
  }
}
```

## Observability

- `/metrics` exposes Prometheus metrics.
- `/health` is a liveness check.
- `/ready` reports Postgres and Redis readiness.
- Logs are structured JSON and include request/workflow IDs where relevant.
- Tool calls log tool name, input hash, duration, status, and errors.
- Run events are persisted and replayable.
- Metrics include run events, replay blocks, quality gate outcomes, queue depth, and dependency degradation.
- Langfuse is a no-op fallback unless credentials are present.

## Governance And Auditability

The runtime stores workflow templates, execution audit events, success/failure counts, tool versions, validation rules, replay decisions, run records, run events, quality reports, and evidence citations. It does not store hidden reasoning or chain-of-thought.

Workflow templates have approval states: `draft`, `approved`, `active`, `deprecated`, and `blocked`. Replay only uses `active` templates. Local mode can auto-approve new templates for demos; production mode creates draft templates and requires approval.

## Production Mode

Set:

```bash
APP_ENV=production
STRICT_RUNTIME=true
ALLOW_DIRECT_EXECUTOR_FALLBACK=false
AUTO_APPROVE_LOCAL_WORKFLOWS=false
```

In production mode, the runtime blocks investigations when required dependencies are unavailable. Postgres is the durable source of truth for run artifacts and audit records; Redis is short-term cache/idempotency state; Temporal is mandatory for workflow execution.

## Tests

```bash
pip install -e ".[dev]"
pytest
```

The tests exercise canonicalization, parameter binding, similarity, replay decisions, workflow registry storage, cache behavior, async run creation, production fail-closed behavior, approval-gated replay, answer quality, direct replay execution, and Temporal workflow shape.
