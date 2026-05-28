import React from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  BarChart3,
  BrainCircuit,
  CheckCircle2,
  Clock3,
  Database,
  FileJson,
  GitBranch,
  History,
  KeyRound,
  Layers3,
  Play,
  RefreshCw,
  RotateCcw,
  Search,
  Server,
  ShieldCheck,
  Workflow
} from "lucide-react";
import "./styles.css";

type AskResponse = {
  request_id: string;
  mode: "planned" | "replayed";
  workflow_id: string;
  canonical_intent: string;
  similarity_score: number;
  bound_params: Record<string, unknown>;
  result: Record<string, unknown> & { summary?: string; recommendation?: string };
  run_status?: string;
  quality_report?: Record<string, unknown>;
};

type Ready = {
  status: string;
  postgres: boolean;
  redis: boolean;
  temporal_mode: string;
  llm_provider: string;
  llm_model: string;
  production_mode: boolean;
  strict_runtime: boolean;
  allow_direct_executor_fallback: boolean;
};

type Runtime = {
  app_env: string;
  llm_provider: string;
  llm_model: string;
  replay_similarity_threshold: number;
  cache_ttl_seconds: number;
  temporal_address: string;
  temporal_namespace: string;
  temporal_task_queue: string;
  langfuse_enabled: boolean;
  otel_enabled: boolean;
  production_mode: boolean;
  strict_runtime: boolean;
  allow_direct_executor_fallback: boolean;
  auto_approve_local_workflows: boolean;
  max_concurrent_runs_per_tenant: number;
};

type WorkflowTemplate = {
  workflow_id: string;
  canonical_intent: string;
  workflow_type: string;
  required_params: string[];
  steps: Array<{ name: string; tool: string; params: Record<string, unknown> }>;
  success_count: number;
  failure_count: number;
  tool_versions: Record<string, string>;
  validation_rules: Record<string, unknown>;
  replay_contract?: Record<string, unknown>;
  approval_state: "draft" | "approved" | "active" | "deprecated" | "blocked";
  approved_by?: string;
  approved_at?: string;
  policy_version?: string;
  review_notes?: string;
};

type Execution = {
  request_id: string;
  workflow_id: string;
  mode: "planned" | "replayed";
  canonical_intent: string;
  similarity_score: number;
  bound_params: Record<string, unknown>;
  summary?: string;
  recommendation?: string;
};

type Schedule = {
  schedule_id: string;
  every_minutes: number;
  query: string;
  status: string;
  note?: string;
};

type AuditEvent = {
  request_id: string;
  workflow_id?: string;
  event_type: string;
  payload: Record<string, unknown>;
};

type MemoryData = {
  entities: Array<Record<string, unknown>>;
  relationships: Array<Record<string, unknown>>;
  entity_counts: Record<string, number>;
};

type QuerySummary = {
  request_id: string;
  query: string;
  user_id: string;
  mode?: "planned" | "replayed";
  workflow_id?: string;
  summary?: string;
  event_count: number;
};

type QueryArtifact = Record<string, unknown> & {
  request_id?: string;
  query?: string;
  workflow?: WorkflowTemplate;
  execution_result?: { executed_steps?: Array<Record<string, unknown>> };
  memory_snapshot?: MemoryData;
  audit_events?: AuditEvent[];
  prompt_understanding?: Record<string, unknown>;
  answer_quality?: Record<string, unknown>;
  events?: Array<{ event_type: string; data: Record<string, unknown> }>;
};

type RunRecord = {
  request_id: string;
  status: string;
  query: string;
  user_id: string;
  tenant_id: string;
  trace_id?: string;
  workflow_id?: string;
  mode?: "planned" | "replayed";
  blocked_reason?: string;
  failed_gates?: string[];
  recovery_guidance?: string;
  quality_report?: Record<string, unknown>;
  result?: Record<string, unknown>;
  updated_at?: string;
};

type RunEvent = {
  request_id: string;
  sequence: number;
  event_type: string;
  data: Record<string, unknown>;
  created_at: string;
};

type ChatMessage = {
  role: "user" | "assistant" | "system";
  text: string;
  mode?: "planned" | "replayed";
};

type LiveEvent = {
  event_type: string;
  data: Record<string, unknown>;
};

type Snapshot = {
  ready?: Ready;
  runtime?: Runtime;
  workflows: WorkflowTemplate[];
  executions: Execution[];
  schedules: Schedule[];
  audit: AuditEvent[];
  memory?: MemoryData;
  queries: QuerySummary[];
  runs: RunRecord[];
  metrics: string;
};

const emptySnapshot: Snapshot = {
  workflows: [],
  executions: [],
  schedules: [],
  audit: [],
  queries: [],
  runs: [],
  metrics: ""
};

const samplePrompts = [
  "Analyze yield excursion for tool T123 for last 24 hours",
  "Investigate yield drop on tool T456 for last 7 days and identify likely equipment signals",
  "Review high-risk lots processed by tool T789 for last 48 hours",
  "Check whether endpoint drift or chamber pressure explains yield excursion for tool T222 last 3 days",
  "Find impacted lots and recommended actions for yield excursion on tool T901 last 12 hours",
  "Run recurring health investigation for tool T333 for last 24 hours",
  "Compare maintenance alarms with yield excursion for tool T555 last 7 days",
  "Assess whether tool T808 should be held after yield degradation last 24 hours"
];

function App() {
  const [apiKey, setApiKey] = React.useState(localStorage.getItem("agentReplayApiKey") || "dev-api-key");
  const [query, setQuery] = React.useState("Analyze yield excursion for tool T123 for last 24 hours");
  const [userId, setUserId] = React.useState("demo-user");
  const [scheduleId, setScheduleId] = React.useState("high-risk-tool-health");
  const [everyMinutes, setEveryMinutes] = React.useState(30);
  const [scheduleQuery, setScheduleQuery] = React.useState("Analyze yield excursion for tool T123 for last 24 hours");
  const [snapshot, setSnapshot] = React.useState<Snapshot>(emptySnapshot);
  const [lastResponse, setLastResponse] = React.useState<AskResponse | Record<string, unknown>>({});
  const [selectedWorkflow, setSelectedWorkflow] = React.useState<WorkflowTemplate | null>(null);
  const [selectedQuery, setSelectedQuery] = React.useState<QueryArtifact | null>(null);
  const [selectedRun, setSelectedRun] = React.useState<RunRecord | null>(null);
  const [selectedRunEvents, setSelectedRunEvents] = React.useState<RunEvent[]>([]);
  const [chatMessages, setChatMessages] = React.useState<ChatMessage[]>([
    {
      role: "assistant",
      text: "Ask a yield, lot, or factory investigation question. I will show canonicalization, replay decision, workflow execution, memory, audit, and storage as the run progresses."
    }
  ]);
  const [liveEvents, setLiveEvents] = React.useState<LiveEvent[]>([]);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState("");
  const [lastRefresh, setLastRefresh] = React.useState("");

  const request = React.useCallback(
    async <T,>(path: string, options: RequestInit = {}): Promise<T> => {
      const response = await fetch(path, {
        ...options,
        headers: {
          "content-type": "application/json",
          "x-api-key": apiKey,
          ...(options.headers || {})
        }
      });
      const text = await response.text();
      const data = text ? JSON.parse(text) : {};
      if (!response.ok) {
        throw new Error(data.detail || response.statusText);
      }
      return data as T;
    },
    [apiKey]
  );

  const refresh = React.useCallback(async () => {
    try {
      localStorage.setItem("agentReplayApiKey", apiKey);
      const [ready, runtime, workflows, executions, schedules, audit, memory, queries, runs, metrics] = await Promise.all([
        fetch("/ready").then((r) => r.json() as Promise<Ready>),
        request<Runtime>("/runtime"),
        request<{ workflows: WorkflowTemplate[] }>("/workflows", { method: "POST" }),
        request<{ executions: Execution[] }>("/executions"),
        request<{ schedules: Schedule[] }>("/schedules"),
        request<{ events: AuditEvent[] }>("/audit"),
        request<MemoryData>("/memory"),
        request<{ queries: QuerySummary[] }>("/queries"),
        request<{ runs: RunRecord[] }>("/runs"),
        fetch("/metrics").then((r) => r.text())
      ]);
      setSnapshot({
        ready,
        runtime,
        workflows: workflows.workflows,
        executions: executions.executions,
        schedules: schedules.schedules,
        audit: audit.events,
        memory,
        queries: queries.queries,
        runs: runs.runs,
        metrics
      });
      setError("");
      setLastRefresh(new Date().toLocaleTimeString());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to refresh runtime state");
    }
  }, [apiKey, request]);

  React.useEffect(() => {
    refresh();
    const id = window.setInterval(refresh, 5000);
    return () => window.clearInterval(id);
  }, [refresh]);

  async function runAsk(nextQuery = query, nextUserId = userId) {
    setBusy(true);
    try {
      const response = await request<AskResponse>("/ask", {
        method: "POST",
        body: JSON.stringify({ query: nextQuery, user_id: nextUserId })
      });
      setLastResponse(response);
      await refresh();
      return response;
    } catch (err) {
      const message = err instanceof Error ? err.message : "Request failed";
      setError(message);
      setLastResponse({ error: message });
    } finally {
      setBusy(false);
    }
  }

  async function runLiveAsk(nextQuery = query, nextUserId = userId) {
    setBusy(true);
    setError("");
    setLiveEvents([]);
    setChatMessages((messages) => [...messages, { role: "user", text: nextQuery }]);
    const params = new URLSearchParams({
      query: nextQuery,
      user_id: nextUserId,
      api_key: apiKey
    });
    const source = new EventSource(`/ask/stream?${params.toString()}`);
    const eventTypes = [
      "request_received",
      "cache_hit",
      "intent_canonicalized",
      "prompt_understood",
      "replay_decision",
      "workflow_reused",
      "planner_started",
      "workflow_generated",
      "parameters_bound",
      "activity_started",
      "activity_completed",
      "activity_heartbeat",
      "answer_quality_validated",
      "memory_written",
      "response_cached",
      "run_blocked",
      "completed",
      "final",
      "error"
    ];
    eventTypes.forEach((eventType) => {
      source.addEventListener(eventType, async (event) => {
        const data = JSON.parse((event as MessageEvent).data || "{}") as Record<string, unknown>;
        if (eventType !== "heartbeat") {
          setLiveEvents((events) => [...events, { event_type: eventType, data }].slice(-80));
        }
        if (eventType === "completed" || eventType === "final") {
          const response = data as AskResponse;
          setLastResponse(response);
          setChatMessages((messages) => [
            ...messages,
            {
              role: "assistant",
              mode: response.mode,
              text: `${response.result?.summary || "Workflow completed."} ${response.result?.recommendation || ""}`.trim()
            }
          ]);
          source.close();
          setBusy(false);
          await refresh();
          if (response.request_id) {
            const detail = await request<{ query: QueryArtifact; run: RunRecord; events: RunEvent[] }>(`/queries/${response.request_id}`);
            setSelectedQuery(detail.query || { request_id: response.request_id, query: nextQuery });
            setSelectedRun(detail.run);
            setSelectedRunEvents(detail.events || []);
          }
        }
        if (eventType === "error") {
          setError(String(data.error || "Stream failed"));
          source.close();
          setBusy(false);
        }
      });
    });
    source.onerror = () => {
      setError("Realtime stream disconnected.");
      source.close();
      setBusy(false);
    };
  }

  async function runDemo() {
    setBusy(true);
    try {
      await runLiveAsk("Analyze yield excursion for tool T123 for last 24 hours", "react-demo");
      window.setTimeout(() => {
        runLiveAsk("Analyze yield excursion for tool T456 for last 7 days", "react-demo");
      }, 1200);
    } finally {
      setBusy(false);
    }
  }

  async function openQuery(requestId: string) {
    const detail = await request<{ query: QueryArtifact; run: RunRecord; events: RunEvent[] }>(`/queries/${requestId}`);
    setSelectedQuery(detail.query || { request_id: requestId, query: detail.run?.query });
    setSelectedRun(detail.run);
    setSelectedRunEvents(detail.events || []);
  }

  async function approveWorkflow(workflowId: string) {
    const response = await request<{ workflow: WorkflowTemplate }>(`/workflows/${workflowId}/approve`, {
      method: "POST",
      headers: { "x-user-role": "approver", "x-user-id": userId },
      body: JSON.stringify({ review_notes: "Approved from operations console." })
    });
    setSelectedWorkflow(response.workflow);
    await refresh();
  }

  async function deprecateWorkflow(workflowId: string) {
    const response = await request<{ workflow: WorkflowTemplate }>(`/workflows/${workflowId}/deprecate`, {
      method: "POST",
      headers: { "x-user-role": "approver", "x-user-id": userId },
      body: JSON.stringify({ review_notes: "Deprecated from operations console." })
    });
    setSelectedWorkflow(response.workflow);
    await refresh();
  }

  async function createSchedule() {
    setBusy(true);
    try {
      const response = await request<Record<string, unknown>>("/schedule", {
        method: "POST",
        body: JSON.stringify({
          schedule_id: scheduleId,
          every_minutes: everyMinutes,
          query: scheduleQuery,
          user_id: userId
        })
      });
      setLastResponse(response);
      await refresh();
    } catch (err) {
      const message = err instanceof Error ? err.message : "Schedule failed";
      setError(message);
      setLastResponse({ error: message });
    } finally {
      setBusy(false);
    }
  }

  const plannedCount = snapshot.executions.filter((item) => item.mode === "planned").length;
  const replayedCount = snapshot.executions.filter((item) => item.mode === "replayed").length;
  const cacheMetric = metricValue(snapshot.metrics, "agent_replay_cache_events_total");
  const plannerMetric = metricValue(snapshot.metrics, "agent_replay_planner_calls_total");

  return (
    <div className="app">
      <aside className="rail">
        <div className="brand">
          <Workflow size={24} />
          <div>
            <strong>agent-replay-lab</strong>
            <span>Operations runtime</span>
          </div>
        </div>
        <nav>
          <a href="#run"><Play size={16} /> Run</a>
          <a href="#monitor"><Activity size={16} /> Monitor</a>
          <a href="#templates"><Layers3 size={16} /> Templates</a>
          <a href="#memory"><GitBranch size={16} /> Memory</a>
          <a href="#audit"><ShieldCheck size={16} /> Audit</a>
        </nav>
        <div className="api-key">
          <label><KeyRound size={14} /> API key</label>
          <input value={apiKey} onChange={(event) => setApiKey(event.target.value)} type="password" />
        </div>
      </aside>

      <main>
        <header className="topbar">
          <div>
            <h1>Replayable Agent Control Plane</h1>
            <p>Plan once, bind fresh parameters, replay deterministic operational workflows.</p>
          </div>
          <div className="top-actions">
            <a className="top-link" href="/metrics" target="_blank" rel="noreferrer">
              <BarChart3 size={16} /> Metrics
            </a>
            <a className="top-link" href="/ready" target="_blank" rel="noreferrer">
              <CheckCircle2 size={16} /> Ready
            </a>
            <a className="top-link" href="/docs" target="_blank" rel="noreferrer">
              <FileJson size={16} /> API
            </a>
            <button className="secondary" onClick={refresh}>
              <RefreshCw size={16} /> Refresh
            </button>
          </div>
        </header>

        {error && <div className="alert">{error}</div>}

        <section id="monitor" className="metrics-grid">
          <StatusCard icon={<Server />} label="API" value={snapshot.ready?.status || "checking"} />
          <StatusCard icon={<Database />} label="Postgres" value={snapshot.ready?.postgres ? "connected" : "fallback"} />
          <StatusCard icon={<Database />} label="Redis" value={snapshot.ready?.redis ? "connected" : "fallback"} />
          <StatusCard icon={<ShieldCheck />} label="Runtime Mode" value={snapshot.runtime?.production_mode ? "production" : "local"} />
          <StatusCard icon={<ShieldCheck />} label="Strict Gates" value={snapshot.runtime?.strict_runtime ? "enabled" : "dev"} />
          <StatusCard icon={<BrainCircuit />} label="LLM" value={`${snapshot.runtime?.llm_provider || "?"} / ${snapshot.runtime?.llm_model || "?"}`} />
          <StatusCard icon={<Layers3 />} label="Templates" value={String(snapshot.workflows.length)} />
          <StatusCard icon={<Play />} label="Planned" value={String(plannedCount)} />
          <StatusCard icon={<RotateCcw />} label="Replayed" value={String(replayedCount)} />
          <StatusCard icon={<BarChart3 />} label="Planner Calls" value={plannerMetric} />
          <StatusCard icon={<History />} label="Cache Events" value={cacheMetric} />
          <StatusCard icon={<Clock3 />} label="Last Refresh" value={lastRefresh || "pending"} />
        </section>

        <section id="run" className="workspace">
          <Panel title="Chat Investigation" icon={<Search />}>
            <div className="prompt-library">
              {samplePrompts.map((prompt) => (
                <button className="prompt-chip" key={prompt} onClick={() => setQuery(prompt)}>
                  {prompt}
                </button>
              ))}
            </div>
            <div className="chat-window">
              {chatMessages.map((message, index) => (
                <div className={`chat-message ${message.role}`} key={`${message.role}-${index}`}>
                  <div className="avatar">{message.role === "user" ? "You" : "AI"}</div>
                  <div className="bubble">
                    {message.mode && <span className={`pill ${message.mode}`}>{message.mode}</span>}
                    <p>{message.text}</p>
                  </div>
                </div>
              ))}
            </div>
            <label>Question</label>
            <textarea value={query} onChange={(event) => setQuery(event.target.value)} />
            <div className="inline">
              <div>
                <label>User ID</label>
                <input value={userId} onChange={(event) => setUserId(event.target.value)} />
              </div>
              <div className="button-row">
                <button disabled={busy} onClick={() => runLiveAsk()}>
                  <Play size={16} /> Run
                </button>
                <button disabled={busy} className="secondary" onClick={runDemo}>
                  <RotateCcw size={16} /> Demo
                </button>
              </div>
            </div>
          </Panel>

          <Panel title="Realtime Execution Trace" icon={<FileJson />}>
            <div className="timeline">
              {liveEvents.map((event, index) => (
                <div className="timeline-row" key={`${event.event_type}-${index}`}>
                  <span className="dot" />
                  <div>
                    <strong>{event.event_type}</strong>
                    <pre>{JSON.stringify(event.data, null, 2)}</pre>
                  </div>
                </div>
              ))}
              {liveEvents.length === 0 && <Empty text="Run a question to watch canonicalization, replay, activities, memory, and audit events in realtime." />}
            </div>
          </Panel>
        </section>

        <section className="workspace">
          <Panel title="Last Response" icon={<FileJson />}>
            <ResultSummary response={lastResponse} />
            <JsonBlock value={lastResponse} />
          </Panel>
          <Panel title="Per-Query Storage Ledger" icon={<Database />}>
            <div className="list">
              {snapshot.queries.map((item) => (
                <button className="ledger-item" key={item.request_id} onClick={() => openQuery(item.request_id)}>
                  <span className={`pill ${item.mode || ""}`}>{item.mode || "running"}</span>
                  <strong>{item.query}</strong>
                  <span>{item.workflow_id || "no workflow yet"} | events {item.event_count}</span>
                  <span>{item.summary || item.request_id}</span>
                </button>
              ))}
              {snapshot.queries.length === 0 && <Empty text="No query artifacts recorded yet." />}
            </div>
          </Panel>
        </section>

        <section className="workspace">
          <Panel title="Recent Executions" icon={<Activity />}>
            <div className="list">
              {snapshot.executions.map((execution) => (
                <div className="item" key={execution.request_id}>
                  <div className="item-head">
                    <span className={`pill ${execution.mode}`}>{execution.mode}</span>
                    <strong>{execution.summary || "completed"}</strong>
                  </div>
                  <div className="meta">{execution.workflow_id} | similarity {execution.similarity_score}</div>
                  <div className="meta">{JSON.stringify(execution.bound_params)}</div>
                </div>
              ))}
              {snapshot.executions.length === 0 && <Empty text="No executions yet." />}
            </div>
          </Panel>

          <Panel title="Durable Runs" icon={<History />}>
            <div className="list">
              {snapshot.runs.map((run) => (
                <button className="ledger-item" key={run.request_id} onClick={() => openQuery(run.request_id)}>
                  <span className={`pill ${run.status}`}>{run.status}</span>
                  <strong>{run.query}</strong>
                  <span>{run.request_id} | {run.workflow_id || "no workflow yet"}</span>
                  <span>{run.blocked_reason || run.recovery_guidance || run.updated_at}</span>
                </button>
              ))}
              {snapshot.runs.length === 0 && <Empty text="No durable runs recorded yet." />}
            </div>
          </Panel>

          <Panel title="Schedules" icon={<Clock3 />}>
            <label>Schedule Query</label>
            <textarea value={scheduleQuery} onChange={(event) => setScheduleQuery(event.target.value)} />
            <div className="inline">
              <div>
                <label>Schedule ID</label>
                <input value={scheduleId} onChange={(event) => setScheduleId(event.target.value)} />
              </div>
              <div>
                <label>Every Minutes</label>
                <input
                  type="number"
                  min={1}
                  value={everyMinutes}
                  onChange={(event) => setEveryMinutes(Number(event.target.value))}
                />
              </div>
            </div>
            <div className="button-row left">
              <button disabled={busy} onClick={createSchedule}>
                <Clock3 size={16} /> Create
              </button>
            </div>
            <div className="list compact">
              {snapshot.schedules.map((schedule) => (
                <div className="item" key={`${schedule.schedule_id}-${schedule.status}`}>
                  <strong>{schedule.schedule_id}</strong>
                  <div className="meta">every {schedule.every_minutes} minutes | {schedule.status}</div>
                  <div className="meta">{schedule.query}</div>
                  {schedule.note && <div className="meta">{schedule.note}</div>}
                </div>
              ))}
            </div>
          </Panel>
        </section>

        <section id="templates" className="workspace">
          <Panel title="Workflow Templates" icon={<Layers3 />}>
            <div className="template-grid">
              {snapshot.workflows.map((template) => (
                <button
                  className={`template-card ${selectedWorkflow?.workflow_id === template.workflow_id ? "selected" : ""}`}
                  key={template.workflow_id}
                  onClick={() => setSelectedWorkflow(template)}
                >
                  <strong>{template.workflow_type}</strong>
                  <span className={`pill ${template.approval_state}`}>{template.approval_state}</span>
                  <span>{template.workflow_id}</span>
                  <span>{template.steps.length} steps | success {template.success_count} | failure {template.failure_count}</span>
                </button>
              ))}
              {snapshot.workflows.length === 0 && <Empty text="No templates stored yet." />}
            </div>
          </Panel>
          <Panel title="Template Detail" icon={<Workflow />}>
            {selectedWorkflow ? (
              <>
                <div className="button-row left">
                  <button onClick={() => approveWorkflow(selectedWorkflow.workflow_id)}>
                    <CheckCircle2 size={16} /> Approve
                  </button>
                  <button className="secondary" onClick={() => deprecateWorkflow(selectedWorkflow.workflow_id)}>
                    <ShieldCheck size={16} /> Deprecate
                  </button>
                </div>
                <JsonBlock value={selectedWorkflow} />
              </>
            ) : (
              <Empty text="Select a workflow template." />
            )}
          </Panel>
        </section>

        <section id="memory" className="workspace">
          <Panel title="Understanding + Quality" icon={<BrainCircuit />}>
            {selectedQuery ? (
              <div className="quality-grid">
                <Dependency title="Understood As" value={selectedQuery.prompt_understanding} />
                <Dependency title="Answer Quality" value={selectedQuery.answer_quality} />
                <Dependency title="Evidence Citations" value={(selectedQuery.answer_quality as Record<string, unknown> | undefined)?.evidence_citations || selectedRun?.quality_report?.evidence_citations || []} />
              </div>
            ) : (
              <Empty text="Select a query to inspect prompt understanding confidence and answer grounding." />
            )}
          </Panel>
          <Panel title="Execution Graph" icon={<GitBranch />}>
            {selectedQuery ? (
              <ExecutionGraph artifact={selectedQuery} />
            ) : (
              <Empty text="Select a query from the storage ledger to render its workflow graph." />
            )}
          </Panel>
          <Panel title="Selected Query Dependencies" icon={<GitBranch />}>
            {selectedQuery ? (
              <div className="dependency-grid">
                <Dependency title="Intent" value={selectedQuery.canonical_intent} />
                <Dependency title="Durable Run Record" value={selectedRun || {}} />
                <Dependency title="Durable Run Events" value={selectedRunEvents} />
                <Dependency title="Prompt Understanding" value={selectedQuery.prompt_understanding} />
                <Dependency title="Replay Decision" value={selectedQuery.replay_decision} />
                <Dependency title="Generated/Reused Workflow" value={selectedQuery.workflow} />
                <Dependency title="Executed Activities" value={selectedQuery.execution_result?.executed_steps || []} />
                <Dependency title="Answer Quality" value={selectedQuery.answer_quality} />
                <Dependency title="Memory Stored" value={selectedQuery.memory_snapshot} />
                <Dependency title="Audit Events" value={selectedQuery.audit_events || []} />
              </div>
            ) : (
              <Empty text="Select a query from the storage ledger to inspect dependencies and stored artifacts." />
            )}
          </Panel>
          <Panel title="Operational Memory" icon={<GitBranch />}>
            <div className="entity-counts">
              {Object.entries(snapshot.memory?.entity_counts || {}).map(([key, value]) => (
                <span className="count-chip" key={key}>{key}: {value}</span>
              ))}
            </div>
            <JsonBlock value={snapshot.memory || { entities: [], relationships: [] }} />
          </Panel>
          <Panel title="Runtime Configuration" icon={<ShieldCheck />}>
            <JsonBlock value={snapshot.runtime || {}} />
          </Panel>
        </section>

        <section id="audit" className="workspace">
          <Panel title="Audit Trail" icon={<ShieldCheck />}>
            <div className="list">
              {snapshot.audit.map((event, index) => (
                <div className="item" key={`${event.request_id}-${event.event_type}-${index}`}>
                  <div className="item-head">
                    <span className="pill audit">{event.event_type}</span>
                    <strong>{event.request_id}</strong>
                  </div>
                  <div className="meta">{event.workflow_id}</div>
                  <div className="meta">{JSON.stringify(event.payload)}</div>
                </div>
              ))}
              {snapshot.audit.length === 0 && <Empty text="No audit events yet." />}
            </div>
          </Panel>
          <Panel title="Prometheus Snapshot" icon={<BarChart3 />}>
            <pre className="metrics">{snapshot.metrics || "No metrics loaded."}</pre>
          </Panel>
        </section>
      </main>
    </div>
  );
}

function Dependency({ title, value }: { title: string; value: unknown }) {
  return (
    <details className="dependency" open={title === "Generated/Reused Workflow"}>
      <summary>{title}</summary>
      <JsonBlock value={value || {}} />
    </details>
  );
}

function ExecutionGraph({ artifact }: { artifact: QueryArtifact }) {
  const steps = artifact.execution_result?.executed_steps || [];
  const workflow = artifact.workflow;
  const nodes = [
    { id: "query", label: "User Query", x: 40, y: 120, kind: "input" },
    { id: "intent", label: "Canonical Intent", x: 220, y: 120, kind: "logic" },
    { id: "decision", label: "Replay Decision", x: 420, y: 120, kind: "logic" },
    { id: "workflow", label: workflow?.workflow_type || "Workflow", x: 640, y: 120, kind: "workflow" },
    ...steps.map((step, index) => ({
      id: String(step.name || `step-${index}`),
      label: String(step.tool || step.name || `step ${index + 1}`),
      x: 120 + (index % 4) * 220,
      y: 290 + Math.floor(index / 4) * 150,
      kind: "tool"
    })),
    { id: "memory", label: "Graph Memory", x: 420, y: 620, kind: "store" },
    { id: "audit", label: "Audit + Metrics", x: 640, y: 620, kind: "store" }
  ];
  const stepEdges = steps.map((step, index) => ({
    from: index === 0 ? "workflow" : String(steps[index - 1].name),
    to: String(step.name),
    label: index === 0 ? "executes" : "output"
  }));
  const edges = [
    { from: "query", to: "intent", label: "canonicalize" },
    { from: "intent", to: "decision", label: "search" },
    { from: "decision", to: "workflow", label: artifact.mode === "replayed" ? "replay" : "plan" },
    ...stepEdges,
    { from: String(steps.at(-1)?.name || "workflow"), to: "memory", label: "store" },
    { from: String(steps.at(-1)?.name || "workflow"), to: "audit", label: "audit" }
  ];
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const width = 980;
  const height = 760;

  return (
    <div className="graph-wrap">
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Workflow execution graph">
        <defs>
          <marker id="arrow" markerWidth="10" markerHeight="10" refX="9" refY="3" orient="auto" markerUnits="strokeWidth">
            <path d="M0,0 L0,6 L9,3 z" fill="#64748b" />
          </marker>
        </defs>
        {edges.map((edge, index) => {
          const from = byId.get(edge.from);
          const to = byId.get(edge.to);
          if (!from || !to) return null;
          const x1 = from.x + 130;
          const y1 = from.y + 32;
          const x2 = to.x;
          const y2 = to.y + 32;
          const midX = (x1 + x2) / 2;
          const midY = (y1 + y2) / 2;
          return (
            <g key={`${edge.from}-${edge.to}-${index}`}>
              <path
                d={`M ${x1} ${y1} C ${midX} ${y1}, ${midX} ${y2}, ${x2} ${y2}`}
                fill="none"
                stroke="#64748b"
                strokeWidth="2"
                markerEnd="url(#arrow)"
              />
              <text x={midX - 20} y={midY - 8} className="edge-label">{edge.label}</text>
            </g>
          );
        })}
        {nodes.map((node) => (
          <g className={`graph-node ${node.kind}`} key={node.id} transform={`translate(${node.x} ${node.y})`}>
            <rect width="150" height="64" rx="8" />
            <text x="12" y="26">{node.label}</text>
            <text x="12" y="46" className="node-subtitle">{node.kind}</text>
          </g>
        ))}
      </svg>
    </div>
  );
}

function StatusCard({ icon, label, value }: { icon: React.ReactNode; label: string; value: string }) {
  return (
    <div className="status-card">
      <div className="status-icon">{icon}</div>
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function Panel({ title, icon, children }: { title: string; icon: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="panel">
      <div className="panel-title">
        {icon}
        <h2>{title}</h2>
      </div>
      {children}
    </div>
  );
}

function Empty({ text }: { text: string }) {
  return <div className="empty">{text}</div>;
}

function JsonBlock({ value }: { value: unknown }) {
  return <pre className="json">{JSON.stringify(value, null, 2)}</pre>;
}

function ResultSummary({ response }: { response: AskResponse | Record<string, unknown> }) {
  if (!("mode" in response)) {
    return null;
  }
  const ask = response as AskResponse;
  return (
    <div className="result-strip">
      <span className={`pill ${ask.mode}`}>{ask.mode}</span>
      <span>{ask.workflow_id}</span>
      <span>similarity {ask.similarity_score}</span>
      <span>{ask.result.summary || "completed"}</span>
    </div>
  );
}

function metricValue(metrics: string, name: string) {
  const lines = metrics.split("\n").filter((line) => line.startsWith(name) && !line.includes("_created"));
  if (lines.length === 0) return "0";
  const total = lines.reduce((sum, line) => {
    const value = Number(line.trim().split(/\s+/).at(-1));
    return sum + (Number.isFinite(value) ? value : 0);
  }, 0);
  return String(Math.round(total * 100) / 100);
}

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
