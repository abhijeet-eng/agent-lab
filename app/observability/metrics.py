from __future__ import annotations

from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from starlette.responses import Response

ASK_COUNTER = Counter("agent_replay_ask_total", "Ask requests", ["mode", "status"])
PLANNER_CALLS = Counter("agent_replay_planner_calls_total", "Planner calls")
REPLAY_DECISIONS = Counter("agent_replay_decisions_total", "Replay decisions", ["decision"])
CACHE_EVENTS = Counter("agent_replay_cache_events_total", "Cache events", ["event"])
TOOL_CALLS = Counter("agent_replay_tool_calls_total", "Tool calls", ["tool", "status"])
TOOL_DURATION = Histogram("agent_replay_tool_duration_seconds", "Tool duration", ["tool"])
WORKFLOW_DURATION = Histogram("agent_replay_workflow_duration_seconds", "Workflow execution duration", ["mode"])


def metrics_response() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
