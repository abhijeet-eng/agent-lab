# agent-replay-lab Architecture Handoff

## Purpose

`agent-replay-lab` is a local-first prototype of a replayable autonomous agent runtime for semiconductor and factory operations. It is designed around one core idea:

> Reason once, store the workflow, then replay deterministic workflows with new parameters instead of repeatedly invoking expensive planning.

The prototype supports yield excursion investigations, but the same architecture can be generalized to lot disposition, equipment health checks, root-cause analysis, dispatching, metrology review, maintenance correlation, and factory operations workflows.

## System Goals

- Accept natural-language operational questions.
- Canonicalize user intent.
- Search reusable workflow templates by semantic similarity for candidate retrieval.
- Replay existing workflows only when the structured replay contract matches.
- Plan and store a new workflow when no reusable template exists.
- Execute workflows durably through Temporal.
- Store long-term workflow and operational memory.
- Cache short-term state and idempotency keys.
- Expose audit, metrics, query artifacts, and realtime execution traces.
- Support OpenAI and local Ollama models.
- Provide a local MCP tool server for deterministic fab tools.

## Why These Components Were Chosen

This platform is intentionally composed like an enterprise operations runtime rather than a chatbot. Each component owns a distinct concern: request handling, prompt understanding, replay safety, durable execution, memory, retrieval, caching, observability, and governance. The separation matters because factory operations workflows need replayability, explainability, auditability, and failure recovery more than they need open-ended conversation.

```mermaid
flowchart TD
  NL["Natural Language Request"] --> Understanding["Prompt Understanding Layer"]
  Understanding --> Contract["Replay Contract Gate"]
  Contract --> Orchestration["Durable Workflow Runtime"]
  Orchestration --> Tools["Versioned Operational Tools"]
  Tools --> Evidence["Evidence-Bound Result"]
  Evidence --> Memory["Operational Memory"]
  Evidence --> Audit["Audit + Metrics"]
  Audit --> Governance["Governance Review"]
```

### FastAPI

FastAPI is used as the API boundary because it is lightweight, async-friendly, Python-native, and easy to operate locally. It exposes the operational runtime through normal HTTP APIs, server-sent events, health checks, readiness checks, metrics, and static UI hosting.

Benefits:

- Gives operators and applications a simple REST/SSE interface.
- Keeps the LLM, replay, Temporal, Redis, Postgres, and memory integrations behind one runtime boundary.
- Supports fast local iteration without requiring a large web framework.
- Provides OpenAPI documentation automatically for integration handoff.
- Fits Python 3.11+ and the data/agent ecosystem used by the prototype.

Why it matters for enterprise workflows:

- The API layer becomes the control plane for auth, rate limits, idempotency, audit enrichment, and tenant-aware routing.
- Long-running investigations can be submitted through the API while progress is streamed or polled separately.
- Operational clients do not need to know whether a run was planned, replayed, cached, or resumed after failure.

### React Operations Console

The React UI is used as an operator console, not a marketing surface. It gives an interactive ChatGPT-like experience while still showing workflow/runtime artifacts that a factory engineer would need: replay decision, prompt understanding, execution trace, generated workflow, dependencies, memory, audit events, runtime config, and metrics.

Benefits:

- Lets users ask investigation questions naturally.
- Shows realtime execution events from `/ask/stream`.
- Makes replay decisions explainable with contract details and failed gates.
- Lets users inspect generated workflow templates and per-query stored artifacts.
- Gives operators feedback quickly without hiding the operational machinery.

Why it matters:

- An autonomous operations platform needs trust. The UI should show what happened, what evidence was used, what workflow executed, and why replay was or was not allowed.
- The console creates a feedback loop for tuning prompt understanding, replay contracts, tools, and governance policy.

### OpenAI and Ollama LLM Provider

The LLM provider abstraction supports OpenAI and local Ollama behind the same methods:

- `canonicalize_intent()`
- `extract_parameters()`
- `generate_structured_plan()`
- `verify_replay_compatibility()`
- `summarize_result()`

Benefits:

- OpenAI mode gives access to high-quality hosted models.
- Ollama mode enables local-first experimentation and offline-friendly development.
- The runtime can switch providers with environment variables.
- The rest of the platform does not depend on provider-specific request formats.
- Malformed JSON handling and safe fallback are centralized.

Why it matters:

- Factory data and operational workflows often have privacy and network constraints. Local model support lets teams prototype without sending data outside the environment.
- Provider abstraction allows model evaluation, fallback, and future routing without rewriting replay logic.
- Structured JSON-only outputs reduce prompt drift and make plans auditable.

Important boundary:

- LLMs are used for understanding, planning, optional verification, and summaries.
- LLMs are not used as the final replay authority.
- LLM chain-of-thought or hidden reasoning is not persisted.

### Replay Contract Layer

The replay contract is the core safety mechanism. Semantic similarity only retrieves candidates; contract matching decides whether replay is allowed.

Benefits:

- Prevents broad canonical intents from causing unsafe replay.
- Allows declared parameter changes such as `tool_id` and `time_range`.
- Blocks objective changes, evidence changes, output-contract changes, tool-chain changes, and higher-risk actions.
- Produces explainable `failed_gates` for UI and audit.
- Enables conservative one-shot verifier use without letting an LLM override hard gates.

Why it matters:

- In semiconductor operations, "similar wording" is not enough. A prompt that asks to compare tools, predict future excursions, release held lots, or use only maintenance history is operationally different from a normal yield excursion analysis.
- Replay must mean "same workflow contract, fresh parameters," not "nearby text."

### Prompt Understanding Layer

Prompt understanding adds structured interpretation before replay:

- `intent_class`
- `objective`
- `requested_operation`
- `evidence_scope`
- `output_type`
- `actionability`
- `risk_level`
- `confidence`
- `ambiguities`

Benefits:

- Detects comparison, prediction, approval, action execution, root-cause depth, and evidence-restricted requests.
- Blocks replay when confidence is low or ambiguity is high.
- Preserves quality by planning conservatively when the request is not clearly replay-safe.
- Gives the UI a human-readable "Understood as..." explanation.

Why it matters:

- Quality-first agents need to know when they do not understand the request well enough.
- Ambiguous operational prompts should not be forced through a cached workflow just because they share words with an older request.

### Temporal

Temporal is chosen for durable workflow execution. The prototype has a direct executor fallback for local convenience, but the target production model is Temporal-first.

Benefits:

- Durable workflow state across process crashes.
- Activity retries, timeouts, heartbeats, and cancellation.
- Schedules for recurring health checks and yield summaries.
- Deterministic workflow replay at the orchestration level.
- Visibility through Temporal UI and execution history.

Why it matters:

- Factory investigations may call slow systems, wait on data availability, or require human approval.
- Temporal lets the runtime survive restarts and continue the same investigation instead of losing state.
- It separates deterministic orchestration from side-effecting tools.

Production rule:

- No LLM calls inside deterministic workflow code.
- LLM calls belong before workflow start or inside explicitly audited activities.

### Postgres and pgvector

Postgres is used for workflow templates, executions, audit history, and persistent structured state. pgvector is used for candidate retrieval by embedding similarity.

Benefits:

- Postgres is reliable, familiar, transactional, and easy to operate.
- JSONB supports workflow templates, contracts, validation rules, and execution artifacts.
- pgvector keeps semantic retrieval close to the registry data.
- SQL gives governance and reporting teams a familiar inspection surface.

Why it matters:

- Workflow memory is not just a cache. It is a governed registry of reusable operational procedures.
- pgvector is useful for finding likely candidates quickly, but it is intentionally not trusted as the replay decision.

### Redis

Redis is used for short-term cache, idempotency, locks, execution state, and optional replay cache.

Benefits:

- Low-latency cache for repeated requests.
- Request idempotency to avoid duplicate investigations.
- Lightweight locks for concurrent workflow/template operations.
- TTL-based state for local development and transient UI status.

Why it matters:

- Operators may retry a request or refresh the UI. Redis helps the platform respond quickly and avoid duplicated side effects.
- In production, Redis should be treated as short-term state, while durable run history belongs in Postgres and Temporal.

### Graphiti-Compatible Memory

Graphiti is the intended graph memory layer. The prototype includes a fallback in-memory implementation with a compatible interface.

Benefits:

- Stores operational entities and relationships rather than only text transcripts.
- Captures tools, lots, workflows, excursions, outcomes, and recommendations.
- Gives future agents context about prior investigations.
- Enables graph queries like "what workflows analyzed this tool?" or "which excursions followed this maintenance pattern?"

Why it matters:

- Factory operations are relationship-heavy: tools process lots, lots have measurements, tools have maintenance events, workflows produce outcomes, outcomes trigger actions.
- Graph memory is better suited than raw chat logs for operational learning.

### Deterministic Factory Tool Layer

The prototype includes mocked but deterministic semiconductor/factory tools:

- `get_lot_data`
- `get_yield_data`
- `get_tool_telemetry`
- `get_maintenance_events`
- `detect_excursion`
- `correlate_signals`
- `recommend_actions`
- `summarize_findings`

Benefits:

- Demonstrates the end-to-end runtime without depending on enterprise systems.
- Produces realistic enough evidence for replay, audit, graph memory, and UI inspection.
- Keeps tests stable because outputs are deterministic.
- Provides a clear contract for future real MES, historian, SPC, metrology, and maintenance integrations.

Why it matters:

- The agent should not hallucinate factory facts. It should call tools, store outputs, and summarize from evidence.
- Mocked deterministic tools let teams validate architecture before connecting sensitive production systems.

### Answer Quality Validator

The answer quality layer checks that final summaries and recommendations are grounded in executed tool outputs.

Benefits:

- Prevents summaries from mentioning tools, lots, signals, or recommendations that were not produced by the workflow.
- Downgrades confidence when evidence is insufficient.
- Surfaces evidence sufficiency in the UI.
- Creates an auditable quality report per request.

Why it matters:

- For this platform, quality is more important than maximizing replay rate or producing fluent answers.
- A result should be evidence-bound, not merely plausible.

### Observability Stack

Observability includes structured JSON logs, Prometheus metrics, OpenTelemetry hooks, optional Langfuse, audit events, and realtime UI trace events.

Benefits:

- Operators see progress while the run executes.
- Engineers see metrics for replay rate, planner calls, cache hits, failures, tool duration, and workflow duration.
- Governance teams can inspect request-level artifacts.
- Langfuse can be enabled without breaking local operation when credentials are missing.

Why it matters:

- Autonomous systems must be debuggable when they are wrong, slow, or conservative.
- Observability is part of the product, not an afterthought.

### MCP Server

The local MCP server exposes the deterministic fab tools and a workflow runner to external MCP-capable clients.

Benefits:

- Lets other agent shells test the same operational tools.
- Provides a clean integration surface for tool calling.
- Keeps tool schemas separate from the FastAPI UI.
- Helps validate the entire flow outside the React console.

Why it matters:

- Enterprise agent platforms often need multiple clients: UI, API, internal assistants, notebooks, and automation jobs.
- MCP makes the tool layer reusable without duplicating tool definitions.

### Docker Compose

Docker Compose is used to define the local runtime topology: Postgres/pgvector, Redis, Temporal, Temporal UI, app, worker, and Prometheus.

Benefits:

- Gives a repeatable local-first environment.
- Documents service dependencies explicitly.
- Lets teams run only the app with fallbacks or the full stack.
- Creates a migration path from local prototype to managed infrastructure.

Why it matters:

- The project should be runnable by another engineer without reverse-engineering hidden dependencies.
- Local-first design lowers the barrier for security review, architecture review, and workflow experimentation.

## High-Level Architecture

```mermaid
flowchart TD
  User["Operator / Engineer"] --> UI["React Operations Console"]
  UI --> API["FastAPI Runtime"]
  API --> Canon["Intent Canonicalizer"]
  Canon --> Contract["Replay Contract Extractor"]
  Contract --> Similarity["Similarity Candidate Search"]
  Similarity --> Decider{"Contract-Gated Replay Decision"}

  Decider -- "Contract match" --> Binder["Parameter Binder"]
  Decider -- "No contract match" --> Planner["Planning Agent"]
  Planner --> Registry["Workflow Registry"]
  Registry --> Binder

  Binder --> Temporal["Temporal Workflow Runtime"]
  Temporal --> Activities["Deterministic Activities"]
  Activities --> Tools["Factory Tool Layer"]

  Tools --> Result["Investigation Result"]
  Result --> Memory["Graphiti-Compatible Memory"]
  Result --> Audit["Audit Ledger"]
  Result --> Metrics["Prometheus Metrics"]
  Result --> Cache["Redis Cache"]
  Result --> UI

  Registry --> PG["Postgres + pgvector"]
  Similarity --> PG
  Cache --> Redis["Redis"]
  Memory --> Graph["Graphiti / Fallback Graph"]
```

## Runtime Request Flow

```mermaid
sequenceDiagram
  participant U as User
  participant UI as React UI
  participant API as FastAPI
  participant LLM as OpenAI/Ollama Provider
  participant REG as Workflow Registry
  participant TEMP as Temporal / Direct Executor
  participant MEM as Graph Memory
  participant AUD as Audit Store
  participant MET as Metrics

  U->>UI: Ask operational question
  UI->>API: GET /ask/stream
  API-->>UI: request_received
  API->>LLM: canonicalize_intent
  LLM-->>API: canonical intent + params
  API-->>UI: intent_canonicalized
  API->>API: extract replay contract
  API-->>UI: replay_contract_extracted
  API->>REG: find similar workflow
  REG-->>API: candidate + score
  API->>API: deterministic contract gates
  API-->>UI: replay_decision

  alt Replay path
    API->>API: bind new parameters
    API-->>UI: workflow_reused
  else Planning path
    API->>LLM: generate structured plan
    LLM-->>API: workflow template JSON
    API->>REG: store workflow template
    API-->>UI: workflow_generated
  end

  API-->>UI: parameters_bound
  API->>TEMP: execute workflow
  loop Each activity
    TEMP-->>UI: activity_started
    TEMP->>TEMP: run deterministic tool
    TEMP-->>UI: activity_completed
  end

  TEMP-->>API: result
  API->>MEM: write entities + relationships
  API->>AUD: write audit events
  API->>MET: update counters/histograms
  API-->>UI: memory_written
  API-->>UI: completed/final
```

## Replay Decision Flow

```mermaid
flowchart TD
  Q["Raw Query"] --> C["Canonicalize Intent"]
  C --> RC["Extract Replay Contract"]
  RC --> E["Create Intent Embedding"]
  E --> S["pgvector Similarity Candidate Search"]
  S --> Score{"Candidate Score >= Threshold?"}
  Score -- "No" --> P["Plan New Workflow"]
  Score -- "Yes" --> Gate{"Contract Gates Pass?"}
  Gate -- "No" --> P
  Gate -- "Yes" --> Verifier{"Optional Verifier Passes?"}
  Verifier -- "No" --> P
  Verifier -- "Yes" --> R["Replay Existing Workflow"]
  R --> Bind["Bind Fresh Parameters"]
  Bind --> Execute["Execute Deterministic Workflow"]

  P --> Validate["Validate Template Schema"]
  Validate --> Store["Store Template + Embedding"]
  Store --> Execute

  Execute --> Persist["Persist Result, Audit, Memory"]
```

Replay safety rule: vector similarity is only a candidate retrieval mechanism. Final replay approval requires a deterministic `ReplayContract` match across workflow type, intent class, objective, required evidence, required tools, output contract, bindable params, non-bindable constraints, risk tier, and tool version policy.

## Replay Contract

Every reusable workflow template carries a `ReplayContract`. The request receives a freshly extracted contract before replay is considered.

```mermaid
classDiagram
  class ReplayContract {
    workflow_type
    intent_class
    objective
    required_evidence
    required_tools
    output_contract
    bindable_params
    non_bindable_constraints
    risk_tier
    tool_version_policy
  }

  class WorkflowTemplate {
    workflow_id
    canonical_intent
    workflow_type
    required_params
    steps
    tool_versions
    validation_rules
    replay_contract
  }

  WorkflowTemplate --> ReplayContract
```

Current yield contract defaults:

```json
{
  "workflow_type": "yield_excursion_analysis",
  "intent_class": "yield_excursion_investigation",
  "objective": "yield_excursion_analysis",
  "required_evidence": [
    "lot_history",
    "yield_timeseries",
    "tool_telemetry",
    "maintenance_events",
    "excursion_detection",
    "signal_correlation",
    "recommended_actions"
  ],
  "required_tools": [
    "get_lot_data",
    "get_yield_data",
    "get_tool_telemetry",
    "get_maintenance_events",
    "detect_excursion",
    "correlate_signals",
    "recommend_actions",
    "summarize_findings"
  ],
  "output_contract": "yield_excursion_summary_with_evidence_and_actions",
  "bindable_params": ["tool_id", "time_range"],
  "non_bindable_constraints": {},
  "risk_tier": "low",
  "tool_version_policy": {
    "get_lot_data": "mock-fab-tools-v1"
  }
}
```

## Replay Gate Matrix

```mermaid
flowchart TD
  Candidate["Candidate from Similarity Search"] --> Sim{"Score >= Threshold"}
  Sim -- "No" --> Block1["Plan New Workflow"]
  Sim -- "Yes" --> Type{"workflow_type exact"}
  Type -- "No" --> Block2["Block Replay"]
  Type -- "Yes" --> Class{"intent_class exact"}
  Class -- "No" --> Block2
  Class -- "Yes" --> Obj{"objective exact"}
  Obj -- "No" --> Block2
  Obj -- "Yes" --> Evidence{"required_evidence subset"}
  Evidence -- "No" --> Block2
  Evidence -- "Yes" --> Tools{"required_tools exact order"}
  Tools -- "No" --> Block2
  Tools -- "Yes" --> Output{"output_contract exact"}
  Output -- "No" --> Block2
  Output -- "Yes" --> Params{"only bindable params differ"}
  Params -- "No" --> Block2
  Params -- "Yes" --> Risk{"risk_tier low"}
  Risk -- "No" --> Block2
  Risk -- "Yes" --> Versions{"tool versions satisfy policy"}
  Versions -- "No" --> Block2
  Versions -- "Yes" --> Replay["Replay Existing Workflow"]
```

Gate outputs are surfaced in query artifacts as:

- `candidate_score`
- `contract_match`
- `failed_gates`
- `verifier_result`
- `decision_reason`
- `replay_allowed`

## Replay Verifier

The optional single-shot verifier is a conservative second check. It is disabled by default with `ENABLE_REPLAY_VERIFIER=false`.

```mermaid
sequenceDiagram
  participant Runtime
  participant Gates as Deterministic Gates
  participant Verifier as Optional LLM Verifier
  participant Executor

  Runtime->>Gates: compare request contract to workflow contract
  alt hard gate failure
    Gates-->>Runtime: failed_gates
    Runtime-->>Runtime: plan new workflow
  else hard gates pass
    Runtime->>Verifier: verify_replay_compatibility
    alt verifier disabled or unavailable
      Runtime->>Executor: replay by deterministic contract
    else verifier compatible + low risk
      Runtime->>Executor: replay
    else verifier rejects or medium/high risk
      Runtime-->>Runtime: plan new workflow
    end
  end
```

The verifier can block replay, but it can never override deterministic hard-gate failures.

Expected verifier JSON:

```json
{
  "compatible": true,
  "reason": "contracts match and risk is low",
  "risk": "low",
  "failed_constraints": []
}
```

## Replay Examples

```mermaid
flowchart TD
  A["Analyze yield excursion for tool T123 for last 24 hours"] --> Plan["Plan + Store Contract"]
  B["Analyze yield excursion for tool T456 for last 7 days"] --> Replay["Replay: only bindable params differ"]
  C["Compare T123 and T456 yield excursions"] --> BlockC["Block: objective/output contract changed"]
  D["Predict whether T123 will excursion tomorrow"] --> BlockD["Block: prediction objective"]
  E["Analyze yield excursion and automatically release held lots"] --> BlockE["Block: action execution risk"]
  F["Find root cause using maintenance history only"] --> BlockF["Block: evidence restriction changed"]
```

## Planning vs Replay

```mermaid
flowchart LR
  subgraph Planning["Planning Path"]
    P1["No Similar Template"]
    P2["Invoke Planner"]
    P3["Generate Workflow JSON"]
    P4["Store Template"]
    P5["Execute"]
    P1 --> P2 --> P3 --> P4 --> P5
  end

  subgraph Replay["Replay Path"]
    R1["Similar Candidate Found"]
    R2["Replay Contract Match"]
    R3["Skip Planner"]
    R4["Bind Declared Params"]
    R5["Execute Same Steps"]
    R1 --> R2 --> R3 --> R4 --> R5
  end
```

## Current Yield Workflow

The prototype currently creates an eight-step yield investigation workflow.

```mermaid
flowchart TD
  Start["Workflow Start"] --> Lot["get_lot_data"]
  Start --> Yield["get_yield_data"]
  Start --> Telemetry["get_tool_telemetry"]
  Start --> Maint["get_maintenance_events"]

  Yield --> Excursion["detect_excursion"]
  Lot --> Correlate["correlate_signals"]
  Telemetry --> Correlate
  Maint --> Correlate
  Excursion --> Correlate

  Correlate --> Actions["recommend_actions"]
  Correlate --> Summary["summarize_findings"]
  Actions --> Summary
  Summary --> Result["Operational Result"]
```

## Workflow Template Shape

Workflow templates are stored as deterministic JSON.

```json
{
  "workflow_type": "yield_excursion_analysis",
  "required_params": ["tool_id", "time_range"],
  "steps": [
    {
      "name": "get_lot_data",
      "tool": "get_lot_data",
      "params": {
        "tool_id": "$tool_id",
        "time_range": "$time_range"
      }
    },
    {
      "name": "detect_excursion",
      "tool": "detect_excursion",
      "params": {
        "yield_data": "$get_yield_data.output"
      }
    }
  ]
}
```

Parameters beginning with `$` are resolved at execution time:

- `$tool_id` means a bound user/query parameter.
- `$get_yield_data.output` means the output of a previous workflow step.

## Deterministic Execution Model

```mermaid
flowchart TD
  Template["Workflow Template"] --> Resolver["Resolve Step Params"]
  Resolver --> Activity["Temporal Activity"]
  Activity --> Tool["Deterministic Tool"]
  Tool --> Output["Step Output"]
  Output --> Store["Step Output Map"]
  Store --> Resolver
```

Important production principle:

> Do not call LLMs inside deterministic Temporal workflow code.

LLM calls should happen before workflow execution or inside activities with explicit audit boundaries. The prototype keeps planning outside the workflow and runs deterministic activities for replay.

## Data Storage Architecture

```mermaid
flowchart TD
  subgraph Postgres["Postgres + pgvector"]
    WT["workflow_templates"]
    AE["audit_events"]
    WE["workflow_executions"]
  end

  subgraph Redis["Redis"]
    ID["Idempotency Keys"]
    LOCK["Locks"]
    STATE["Short-Term Execution State"]
    CACHE["Replay Cache"]
  end

  subgraph GraphMemory["Graphiti-Compatible Memory"]
    Tool["Tool Entities"]
    Lot["Lot Entities"]
    WF["Workflow Entities"]
    Exc["Excursion Entities"]
    Outcome["Outcome Entities"]
  end

  API["FastAPI Runtime"] --> WT
  API --> AE
  API --> WE
  API --> ID
  API --> LOCK
  API --> STATE
  API --> CACHE
  API --> Tool
  API --> Lot
  API --> WF
  API --> Exc
  API --> Outcome
```

## Workflow Registry Schema

```mermaid
erDiagram
  WORKFLOW_TEMPLATES {
    text workflow_id PK
    text canonical_intent
    vector intent_embedding
    text workflow_type
    jsonb required_params
    jsonb steps
    jsonb tool_versions
    jsonb validation_rules
    jsonb replay_contract
    timestamptz created_at
    timestamptz updated_at
    timestamptz last_used_at
    int success_count
    int failure_count
  }

  AUDIT_EVENTS {
    bigint event_id PK
    text request_id
    text workflow_id
    text event_type
    jsonb payload
    timestamptz created_at
  }

  WORKFLOW_EXECUTIONS {
    text execution_id PK
    text request_id
    text workflow_id
    text user_id
    text mode
    text status
    jsonb bound_params
    jsonb result
    timestamptz started_at
    timestamptz completed_at
  }

  WORKFLOW_TEMPLATES ||--o{ AUDIT_EVENTS : produces
  WORKFLOW_TEMPLATES ||--o{ WORKFLOW_EXECUTIONS : executes
```

## Graph Memory Model

```mermaid
graph TD
  UQ["UserQuery"] -->|requested| WF["Workflow"]
  WF -->|analyzed| Tool["Tool"]
  Tool -->|had| Exc["Excursion"]
  Exc -->|occurred_during| TR["TimeRange"]
  WF -->|generated| Out["Outcome"]
  Out -->|recommended| Action["Action"]
  Tool -->|processed| Lot["Lot"]
```

## Realtime Observability Flow

The UI uses server-sent events from `/ask/stream`.

```mermaid
sequenceDiagram
  participant UI as React UI
  participant API as /ask/stream
  participant Runtime as AgentReplayRuntime
  participant Executor as WorkflowExecutor

  UI->>API: EventSource(query, user_id, api_key)
  API->>Runtime: handle_ask(..., emit)
  Runtime-->>UI: request_received
  Runtime-->>UI: intent_canonicalized
  Runtime-->>UI: replay_decision
  Runtime-->>UI: workflow_generated or workflow_reused
  Runtime-->>UI: parameters_bound
  Runtime->>Executor: execute(..., emit)
  Executor-->>UI: activity_started
  Executor-->>UI: activity_completed
  Runtime-->>UI: memory_written
  Runtime-->>UI: response_cached
  Runtime-->>UI: completed
  API-->>UI: final
```

## UI Architecture

```mermaid
flowchart TD
  Browser["Browser"] --> React["React Operations Console"]
  React --> Ask["/ask/stream"]
  React --> Queries["/queries + /queries/{id}"]
  React --> Runtime["/runtime"]
  React --> Memory["/memory"]
  React --> Audit["/audit"]
  React --> Metrics["/metrics"]
  React --> Ready["/ready"]

  React --> Chat["Chat Investigation"]
  React --> Timeline["Realtime Execution Trace"]
  React --> Ledger["Per-Query Storage Ledger"]
  React --> Graph["Execution Graph"]
  React --> Templates["Workflow Template Viewer"]
  React --> Prom["Prometheus Snapshot"]
```

## UI Panels

```mermaid
flowchart LR
  UI["React UI"] --> A["Chat Investigation"]
  UI --> B["Realtime Execution Trace"]
  UI --> C["Last Response"]
  UI --> D["Per-Query Storage Ledger"]
  UI --> E["Recent Executions"]
  UI --> F["Schedules"]
  UI --> G["Workflow Templates"]
  UI --> H["Execution Graph"]
  UI --> I["Selected Query Dependencies"]
  UI --> J["Operational Memory"]
  UI --> K["Audit Trail"]
  UI --> L["Prometheus Snapshot"]
```

## UI Walkthrough Screenshots

The UI is meant to feel like an operational control plane with a conversational entry point, not a simple chatbot. The operator asks a question on the left, watches realtime canonicalization/replay/activity events, and can inspect the generated workflow, memory, audit trail, and metrics from the same screen.

Animated walkthrough:

![agent-replay-lab UI walkthrough](assets/ui-walkthrough.gif)

Production hardening walkthrough:

![Production hardening UI walkthrough](assets/ui-production-hardening-walkthrough.gif)

Runtime status, strict/degraded dependency cards, chat entry, and replay metrics:

![Production hardening dashboard](assets/ui-production-hardening.png)

Durable runs, per-query storage ledger, and execution history:

![Quality and durable run view](assets/ui-quality-audit.png)

Governance/template area and operational drill-down view:

![Governance template view](assets/ui-governance-templates.png)

Chat and realtime execution view:

![Realtime operations dashboard](assets/ui-realtime-dashboard.png)

Workflow templates, sample prompts, graph area, memory, and runtime configuration:

![Workflow template and prompt view](assets/ui-graph-prompts.png)

Replay smoke test with planned and replayed executions, audit trail, and Prometheus snapshot:

![Replay smoke test dashboard](assets/ui-replay-smoke.png)

UI design intent:

- The top status cards show whether core dependencies are connected or using fallback mode.
- The chat panel keeps the interaction natural for engineers who do not want to manually build workflow JSON.
- The realtime execution trace exposes canonicalization, replay decisions, activity starts/completions, memory writes, cache events, and final response events.
- The storage ledger makes every query inspectable after execution.
- The workflow template viewer lets reviewers see exactly what was generated and whether it is reusable.
- The execution graph shows how the query, intent, workflow, tools, memory, audit, and result relate.
- The memory and audit panels make the runtime explainable and governance-friendly.
- The Prometheus snapshot gives a raw metrics view when a full Prometheus UI is not running.

## Execution Graph

The UI renders a lightweight SVG graph without requiring external graph dependencies.

```mermaid
flowchart TD
  Query["User Query"] --> Intent["Canonical Intent"]
  Intent --> Decision["Replay Decision"]
  Decision --> Workflow["Workflow Template"]
  Workflow --> T1["Tool Step 1"]
  T1 --> T2["Tool Step 2"]
  T2 --> T3["Tool Step N"]
  T3 --> Memory["Graph Memory"]
  T3 --> Audit["Audit + Metrics"]
```

## MCP Tool Server

The repo includes a local stdio MCP server:

```bash
python -m app.mcp.server
```

Tools:

- `get_lot_data`
- `get_yield_data`
- `get_tool_telemetry`
- `get_maintenance_events`
- `detect_excursion`
- `correlate_signals`
- `recommend_actions`
- `summarize_findings`
- `run_yield_excursion_workflow`

```mermaid
flowchart TD
  MCPClient["MCP Client"] --> MCP["agent-replay-lab MCP Server"]
  MCP --> Lot["get_lot_data"]
  MCP --> Yield["get_yield_data"]
  MCP --> Telemetry["get_tool_telemetry"]
  MCP --> Maint["get_maintenance_events"]
  MCP --> Detect["detect_excursion"]
  MCP --> Corr["correlate_signals"]
  MCP --> Actions["recommend_actions"]
  MCP --> Summary["summarize_findings"]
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

## API Surface

```mermaid
flowchart TD
  API["FastAPI"] --> Health["GET /health"]
  API --> Ready["GET /ready"]
  API --> Metrics["GET /metrics"]
  API --> Ask["POST /ask"]
  API --> Stream["GET /ask/stream"]
  API --> Workflows["POST /workflows"]
  API --> Schedule["POST /schedule"]
  API --> Schedules["GET /schedules"]
  API --> Queries["GET /queries"]
  API --> QueryDetail["GET /queries/{request_id}"]
  API --> Runtime["GET /runtime"]
  API --> Memory["GET /memory"]
  API --> Audit["GET /audit"]
  API --> UI["GET /ui"]
```

## LLM Provider Design

```mermaid
flowchart TD
  Runtime["Runtime"] --> Provider{"LLM_PROVIDER"}
  Provider -- "openai" --> OpenAI["OpenAI Chat Completions"]
  Provider -- "ollama" --> Ollama["Ollama /api/generate"]
  Provider -- "missing key or fallback" --> Local["Deterministic Local Planner"]

  OpenAI --> JSON["Structured JSON Parser"]
  Ollama --> JSON
  Local --> JSON
  JSON --> Runtime
```

Implementation requirements:

- Structured JSON only.
- Retry malformed outputs.
- Repair simple JSON formatting issues.
- Do not persist chain-of-thought.
- Prefer deterministic prompts.
- Gracefully fail or fallback when Ollama is unavailable.

## Temporal Runtime Design

```mermaid
flowchart TD
  API["FastAPI Runtime"] --> Client["Temporal Client"]
  Client --> WF["YieldInvestigationWorkflow"]
  WF --> A1["get_lot_data_activity"]
  WF --> A2["get_yield_data_activity"]
  WF --> A3["get_tool_telemetry_activity"]
  WF --> A4["get_maintenance_events_activity"]
  WF --> A5["detect_excursion_activity"]
  WF --> A6["correlate_signals_activity"]
  WF --> A7["recommend_actions_activity"]
  WF --> A8["summarize_findings_activity"]
  A8 --> Result["Workflow Result"]
```

Production rules:

- Use retry policies on activities.
- Use timeouts on activities.
- Keep workflow code deterministic.
- Keep LLM calls out of workflow code.
- Version activity/tool behavior.
- Store workflow template versions.

## Long-Running Task Model

The current prototype can execute short investigations synchronously for local demo convenience. A production implementation should treat every investigation as a durable run and return immediately with a status URL.

```mermaid
sequenceDiagram
  participant UI as React UI
  participant API as FastAPI
  participant DB as Run Store
  participant T as Temporal
  participant W as Worker

  UI->>API: POST /ask
  API->>DB: create run(status=queued)
  API->>T: start workflow
  API-->>UI: request_id + status_url + stream_url
  UI->>API: subscribe /runs/{id}/events
  T->>W: execute activities
  loop workflow progress
    W->>DB: append progress event
    API-->>UI: SSE progress event
  end
  W->>DB: store final result + quality report
  API-->>UI: completed event
```

Recommended long-running API shape:

```mermaid
flowchart TD
  Submit["POST /ask"] --> Queued["202 Accepted: queued"]
  Queued --> Status["GET /runs/{request_id}"]
  Queued --> Events["GET /runs/{request_id}/events"]
  Status --> Partial["Current State + Partial Outputs"]
  Events --> Stream["SSE / WebSocket Progress"]
  Partial --> Actions["Cancel / Retry / Approve"]
```

Recommended response:

```json
{
  "request_id": "req_...",
  "status": "queued",
  "workflow_id": "wf_...",
  "status_url": "/runs/req_...",
  "stream_url": "/runs/req_.../events"
}
```

Recommended run states:

- `queued`
- `canonicalized`
- `replay_decided`
- `planned`
- `activity_started`
- `activity_heartbeat`
- `activity_completed`
- `waiting_for_approval`
- `completed`
- `failed`
- `cancelled`

Long-running implementation requirements:

- FastAPI should not block waiting for Temporal completion by default.
- Temporal owns execution, retries, timeouts, heartbeats, and recovery.
- Each activity should heartbeat during slow external calls.
- Partial outputs should be persisted after every activity.
- Tool calls must be idempotent using request/activity IDs.
- UI should render progress from persisted events, not in-memory-only events.
- Current synchronous `/ask` behavior should become `POST /ask?wait=true` for demos.

```mermaid
flowchart LR
  Fast["Fast Feedback"] --> A["Return request_id immediately"]
  Quality["Quality"] --> B["Durable Temporal execution"]
  Safety["Safety"] --> C["Persist every step and heartbeat"]
  UX["UI"] --> D["Realtime progress stream"]
  Governance["Governance"] --> E["Human approval gates"]
```

## Caching and Idempotency

```mermaid
flowchart TD
  Query["user_id + query"] --> Key["Idempotency Cache Key"]
  Key --> Redis{"Redis Hit?"}
  Redis -- "Yes" --> Cached["Return Cached Response"]
  Redis -- "No" --> Run["Execute Request Flow"]
  Run --> Store["Cache Final Response"]
```

Current cache key:

```text
idempotency:{user_id}:{normalized_query}
```

Production enhancements:

- Add tenant ID.
- Add model/tool version.
- Add workflow registry version.
- Add TTL by workflow type.
- Add explicit bypass option.

## Audit and Governance

Every request should preserve:

- `request_id`
- `workflow_id`
- canonical intent
- request replay contract
- replay decision
- candidate score
- contract match status
- failed replay gates
- optional verifier result
- bound parameters
- workflow template
- tool versions
- activity inputs/outputs or hashes
- memory writes
- final result
- errors and retries

```mermaid
flowchart TD
  Run["Request Run"] --> Event1["workflow_execution_started"]
  Run --> Event2["activity_started"]
  Run --> Event3["activity_completed"]
  Run --> Event4["memory_written"]
  Run --> Event5["workflow_execution_completed"]
  Event1 --> Audit["Audit Trail"]
  Event2 --> Audit
  Event3 --> Audit
  Event4 --> Audit
  Event5 --> Audit
```

## Security Model

```mermaid
flowchart TD
  Request["HTTP Request"] --> Auth["API Key Middleware"]
  Auth -- "valid" --> Route["API Route"]
  Auth -- "invalid" --> Reject["401 Unauthorized"]
  Route --> Redaction["Sensitive Field Redaction"]
  Redaction --> Logs["Structured JSON Logs"]
```

Prototype controls:

- API key middleware.
- Env-based secrets.
- Sensitive field redaction.
- No hardcoded production credentials.

Production additions:

- OAuth/OIDC.
- Tenant isolation.
- RBAC/ABAC.
- Row-level security.
- Secret manager integration.
- Request signing for machine clients.

## Observability

```mermaid
flowchart TD
  Runtime["Runtime"] --> Logs["Structured JSON Logs"]
  Runtime --> Prom["Prometheus Metrics"]
  Runtime --> OTel["OpenTelemetry"]
  Runtime --> Langfuse["Langfuse Optional"]
  Runtime --> UI["Realtime UI Trace"]
```

Metrics tracked:

- ask request counts
- planner calls
- replay decisions
- cache hits/misses
- tool calls
- tool durations
- workflow durations
- failures

## Local Development Deployment

```mermaid
flowchart TD
  Compose["docker compose up"] --> PG["Postgres + pgvector"]
  Compose --> Redis["Redis"]
  Compose --> Temporal["Temporal"]
  Compose --> TUI["Temporal UI"]
  Compose --> App["FastAPI App"]
  Compose --> Worker["Temporal Worker"]
  Compose --> Prom["Prometheus"]

  Local["Local Ollama"] --> App
  Browser["Browser"] --> App
```

## Production Reliability Posture

The hardening pass changes the platform posture from "demo fallback first" to "production fail closed." Local mode still supports direct execution and in-memory fallbacks for demos, but production mode treats missing dependencies as blocking reliability failures.

```mermaid
flowchart TD
  Ask["POST /ask"] --> Mode{"Production Mode?"}
  Mode -- "No" --> Local["Local/dev: allow explicit fallbacks"]
  Mode -- "Yes" --> Gates["Dependency Gates"]
  Gates --> PG{"Postgres ready?"}
  PG -- "No" --> Block["Block Run"]
  PG -- "Yes" --> Redis{"Redis ready?"}
  Redis -- "No" --> Block
  Redis -- "Yes" --> Temporal{"Temporal ready?"}
  Temporal -- "No" --> Block
  Temporal -- "Yes" --> LLM{"Required LLM ready?"}
  LLM -- "No" --> Block
  LLM -- "Yes" --> Run["Create Durable Run"]
  Local --> Run
```

Production defaults:

- Postgres is the durable source of truth for runs, events, templates, and audit artifacts.
- Redis is short-term cache/idempotency state only.
- Temporal is mandatory for production workflow execution.
- Direct execution fallback is local/dev only.
- Newly planned templates are draft in production and cannot replay until approved.
- Replay requires an active template, exact replay contract compatibility, and tool-version compatibility.
- Ambiguous or high-risk prompt understanding blocks execution before tools run.

## Fail-Closed Dependency Matrix

| Dependency | Local/dev behavior | Production behavior | Reason |
| --- | --- | --- | --- |
| Postgres | Use in-memory run/template/audit fallback | Block run | Run history and audit must be durable |
| Redis | Use in-memory cache fallback | Block run | Idempotency and locks must be reliable |
| Temporal | Use direct executor if enabled | Block run | Workflow durability must not be optional |
| LLM provider | Use deterministic fallback when possible | Block if required provider is unavailable | Prompt understanding/planning policy must be explicit |
| Graphiti | Use compatible fallback graph | Allow degraded memory with visible status | Graph memory is important but not required to execute a run |
| Langfuse/OTel | No-op fallback | No-op unless configured | Observability export should not stop local execution |

## Durable Run Lifecycle

`POST /ask` now defaults to async submission. The synchronous path remains available as `POST /ask?wait=true` for demos and tests.

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> running
  running --> canonicalized
  canonicalized --> replay_decided
  replay_decided --> replayed
  replay_decided --> planned
  planned --> completed
  replayed --> completed
  running --> blocked
  running --> failed
  queued --> cancelled
  running --> cancelled
  failed --> queued: retry
  blocked --> queued: retry after clarification
```

Durable APIs:

- `POST /ask?wait=false`: create run and return `202 Accepted`.
- `POST /ask?wait=true`: demo-compatible sync response.
- `GET /runs/{request_id}`: current state, partial outputs, replay decision, quality report, final result.
- `GET /runs/{request_id}/events`: replay persisted progress events over SSE.
- `POST /runs/{request_id}/cancel`: mark run cancelled.
- `POST /runs/{request_id}/retry`: create a new run from the previous request.

```mermaid
sequenceDiagram
  participant UI
  participant API
  participant DB as Postgres Run Store
  participant T as Temporal
  participant W as Worker

  UI->>API: POST /ask
  API->>DB: create run(status=queued)
  API-->>UI: 202 request_id + status_url + stream_url
  API->>T: start workflow execution
  UI->>API: GET /runs/{id}/events
  W->>DB: append activity/event/partial output
  API-->>UI: persisted SSE event
  W->>DB: store final result + quality report
  API-->>UI: completed status
```

## Workflow Approval Lifecycle

Workflow memory is governed. A planned workflow is not automatically replay-safe in production just because it executed once.

```mermaid
stateDiagram-v2
  [*] --> draft
  draft --> active: approver review
  active --> deprecated: replacement or policy change
  active --> blocked: quality/security issue
  deprecated --> active: explicit reapproval
  blocked --> draft: remediation
```

Replay only uses `active` templates. Local mode can auto-approve newly planned templates for the demo flow; production mode stores new templates as `draft`.

Approval APIs:

- `POST /workflows/{workflow_id}/approve`
- `POST /workflows/{workflow_id}/deprecate`

Approval requires `x-user-role: approver` or `x-user-role: admin` and persists actor, notes, approval timestamp, and policy version.

## Tool Contract Model

Each tool has an explicit versioned contract.

```mermaid
classDiagram
  class ToolContract {
    tool_name
    version
    evidence_type
    side_effect_level
    input_schema
    output_schema
    timeout_seconds
    retry_attempts
    idempotency_key_fields
  }

  class ToolCall {
    request_id
    workflow_id
    tool_name
    input_hash
    output_hash
    duration
    status
  }

  ToolCall --> ToolContract
```

Tool execution now validates required input fields before calling the tool and required output fields after execution. If a tool violates its contract, execution fails and the run records the error. This prevents downstream summaries from relying on malformed or incomplete evidence.

## Evidence Citation and Quality Gate Model

The quality gate ties final answers to executed evidence.

```mermaid
flowchart TD
  Steps["Executed Tool Steps"] --> Citations["Evidence Citations"]
  Citations --> Summary["Final Summary"]
  Citations --> Recommendations["Recommendations"]
  Summary --> Gate{"Quality Gate"}
  Recommendations --> Gate
  Gate -- "passed" --> Return["Return Result"]
  Gate -- "warning" --> Cautious["Return Provisional Result"]
  Gate -- "blocked" --> Blocked["Block Confident Answer"]
```

Quality reports include:

- `grounded`
- `evidence_sufficient`
- `confidence`
- `missing_evidence`
- `unsupported_claims`
- `evidence_citations`
- `quality_gate_status`

Recommendations require matching evidence, and unsupported claims are surfaced in the UI and audit artifacts.

## Replay Safety Matrix

| Gate | Replay requirement | Failure behavior |
| --- | --- | --- |
| Candidate retrieval | similarity above threshold | plan or block, never replay |
| Approval state | template must be `active` | block replay |
| Workflow type | exact match | block replay |
| Intent class | exact match | block replay |
| Objective | exact match | block replay |
| Evidence | request evidence subset of template evidence | block replay |
| Required tools | approved tool chain match | block replay |
| Output contract | exact match | block replay |
| Bindable params | only declared params differ | block replay |
| Risk tier | low risk only | block replay |
| Tool versions | all versions satisfy policy | block replay |
| Optional verifier | compatible and low risk | verifier can block, never override |

## Observability and Audit Trace

```mermaid
flowchart TD
  Request["API Request"] --> Trace["trace_id"]
  Trace --> Run["Run Record"]
  Trace --> Replay["Replay Decision"]
  Trace --> Temporal["Temporal Workflow"]
  Trace --> Activity["Activity"]
  Activity --> Tool["Tool Contract Validation"]
  Tool --> Quality["Quality Gate"]
  Quality --> Memory["Memory Write"]
  Quality --> Audit["Audit Event"]
  Quality --> Metrics["Prometheus Metrics"]
```

New metrics include:

- `agent_replay_run_events_total`
- `agent_replay_quality_gates_total`
- `agent_replay_replay_blocks_total`
- `agent_replay_dependency_degradation_total`
- `agent_replay_run_queue_depth`

Audit events include tenant and trace identifiers where available.

## Production Readiness Checklist

- Run in `APP_ENV=production` with `STRICT_RUNTIME=true`.
- Set `ALLOW_DIRECT_EXECUTOR_FALLBACK=false`.
- Set `AUTO_APPROVE_LOCAL_WORKFLOWS=false`.
- Confirm `/ready` shows required dependencies connected.
- Confirm `/ask` returns durable `request_id`, `status_url`, and `stream_url`.
- Confirm `/runs/{request_id}/events` can replay events after UI reconnect.
- Confirm new workflow templates start as `draft`.
- Approve templates before replay testing.
- Confirm high-similarity but contract-mismatched prompts do not replay.
- Confirm quality report includes evidence citations.
- Confirm Prometheus captures replay blocks, quality gates, run events, and dependency degradation.
- Confirm audit events include request ID, workflow ID, tenant ID, trace ID, and decision artifacts.

## Production Implementation Roadmap

```mermaid
flowchart TD
  P0["Current Hardened Prototype"] --> P1["Real Graphiti Backend"]
  P1 --> P2["Temporal Test Server + Recovery Tests"]
  P2 --> P3["Embedding Model + Drift Monitoring"]
  P3 --> P4["Workflow Version Migration"]
  P4 --> P5["RBAC + Tenant Isolation"]
  P5 --> P6["Human Approval Gates For Actions"]
  P6 --> P7["Production Dashboards + Alerts"]
  P7 --> P8["Enterprise System Connectors"]
```

Recommended next steps:

1. Replace fallback graph memory with real Graphiti persistence.
2. Replace deterministic hash embeddings with a governed embedding model and drift monitoring.
3. Add CI-backed Temporal integration tests with a real Temporal test server.
4. Add workflow template version migration and rollback policy.
5. Enforce RBAC and tenant scoping across all API and SQL reads/writes.
6. Add human approval gates for tools that perform production actions.
7. Add dashboard JSON and alert rules for Prometheus/Grafana.
8. Add deployment profiles for local, staging, and production.
9. Add real MES/historian/SPC/metrology/maintenance connectors behind the tool contract layer.

## Key Design Principles

- Do not build a chatbot; build a workflow runtime.
- Separate reasoning/planning from deterministic execution.
- Store reusable workflows, not hidden reasoning.
- Prefer replay over repeated planning.
- Make every action inspectable.
- Treat every tool call as auditable.
- Version tools and workflow templates.
- Keep memory structured and queryable.
- Make operational state visible in the UI.

## Glossary

- **Canonical intent**: Normalized representation of a user request.
- **Workflow template**: JSON definition of reusable deterministic steps.
- **Replay**: Executing an existing workflow template with new declared bindable parameters after the replay contract passes all hard gates.
- **Planning path**: Generating a new workflow when no reusable template exists.
- **Replay contract**: Structured reusable-workflow compatibility contract containing objective, evidence, tool chain, output contract, bindable params, constraints, risk tier, and tool version policy.
- **Replay decision**: Contract-gated decision that uses similarity only for candidate retrieval.
- **Tool contract**: Versioned input/output/evidence policy for an operational tool.
- **Evidence citation**: Reference from a final claim or quality report back to a specific executed tool output.
- **Quality gate**: Validation layer that marks an answer passed, warning, or blocked based on evidence grounding.
- **Activity**: Temporal unit of work wrapping a deterministic tool call.
- **Graph memory**: Operational entity and relationship store.
- **Query artifact**: Per-request record of intent, decision, workflow, execution, memory, audit, and response.
- **Run**: Durable long-running investigation instance tracked by request ID, progress events, partial outputs, and final result.
