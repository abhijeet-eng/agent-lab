from __future__ import annotations

import logging
import time
from typing import Any

try:
    from temporalio import activity
except Exception:  # pragma: no cover
    activity = None

from app.agents.tools import TOOL_REGISTRY
from app.observability.logging import stable_hash
from app.observability.metrics import TOOL_CALLS, TOOL_DURATION

logger = logging.getLogger(__name__)


async def _run_tool(tool_name: str, params: dict[str, Any]) -> dict[str, Any]:
    start = time.perf_counter()
    status = "ok"
    try:
        output = await TOOL_REGISTRY[tool_name](**params)
        return output
    except Exception:
        status = "error"
        raise
    finally:
        duration = time.perf_counter() - start
        TOOL_CALLS.labels(tool_name, status).inc()
        TOOL_DURATION.labels(tool_name).observe(duration)
        logger.info(
            "tool_call",
            extra={
                "tool_name": tool_name,
                "input_hash": stable_hash(params),
                "duration": duration,
                "status": status,
            },
        )


async def get_lot_data_activity(params: dict[str, Any]) -> dict[str, Any]:
    return await _run_tool("get_lot_data", params)


async def get_yield_data_activity(params: dict[str, Any]) -> dict[str, Any]:
    return await _run_tool("get_yield_data", params)


async def detect_excursion_activity(params: dict[str, Any]) -> dict[str, Any]:
    return await _run_tool("detect_excursion", params)


async def summarize_findings_activity(params: dict[str, Any]) -> dict[str, Any]:
    return await _run_tool("summarize_findings", params)


async def get_tool_telemetry_activity(params: dict[str, Any]) -> dict[str, Any]:
    return await _run_tool("get_tool_telemetry", params)


async def get_maintenance_events_activity(params: dict[str, Any]) -> dict[str, Any]:
    return await _run_tool("get_maintenance_events", params)


async def correlate_signals_activity(params: dict[str, Any]) -> dict[str, Any]:
    return await _run_tool("correlate_signals", params)


async def recommend_actions_activity(params: dict[str, Any]) -> dict[str, Any]:
    return await _run_tool("recommend_actions", params)


if activity:
    get_lot_data_activity = activity.defn(name="get_lot_data_activity")(get_lot_data_activity)
    get_yield_data_activity = activity.defn(name="get_yield_data_activity")(get_yield_data_activity)
    detect_excursion_activity = activity.defn(name="detect_excursion_activity")(detect_excursion_activity)
    summarize_findings_activity = activity.defn(name="summarize_findings_activity")(summarize_findings_activity)
    get_tool_telemetry_activity = activity.defn(name="get_tool_telemetry_activity")(get_tool_telemetry_activity)
    get_maintenance_events_activity = activity.defn(name="get_maintenance_events_activity")(
        get_maintenance_events_activity
    )
    correlate_signals_activity = activity.defn(name="correlate_signals_activity")(correlate_signals_activity)
    recommend_actions_activity = activity.defn(name="recommend_actions_activity")(recommend_actions_activity)
