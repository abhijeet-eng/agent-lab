from __future__ import annotations

import asyncio
import json
import sys
from typing import Any

from app.agents.tools import (
    correlate_signals,
    detect_excursion,
    get_lot_data,
    get_maintenance_events,
    get_tool_telemetry,
    get_yield_data,
    recommend_actions,
    summarize_findings,
)
from app.replay.param_binder import resolve_params


TOOLS: dict[str, dict[str, Any]] = {
    "get_lot_data": {
        "description": "Return deterministic mocked lot data for a semiconductor tool and time range.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tool_id": {"type": "string"},
                "time_range": {"type": "string"},
            },
            "required": ["tool_id", "time_range"],
        },
    },
    "get_yield_data": {
        "description": "Return deterministic mocked yield series for a semiconductor tool and time range.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tool_id": {"type": "string"},
                "time_range": {"type": "string"},
            },
            "required": ["tool_id", "time_range"],
        },
    },
    "detect_excursion": {
        "description": "Detect yield excursions from yield data.",
        "inputSchema": {
            "type": "object",
            "properties": {"yield_data": {"type": "object"}},
            "required": ["yield_data"],
        },
    },
    "get_tool_telemetry": {
        "description": "Return deterministic mocked telemetry for chamber pressure, RF, temperature, and endpoint drift.",
        "inputSchema": {
            "type": "object",
            "properties": {"tool_id": {"type": "string"}, "time_range": {"type": "string"}},
            "required": ["tool_id", "time_range"],
        },
    },
    "get_maintenance_events": {
        "description": "Return deterministic mocked maintenance and alarm context for a tool.",
        "inputSchema": {
            "type": "object",
            "properties": {"tool_id": {"type": "string"}, "time_range": {"type": "string"}},
            "required": ["tool_id", "time_range"],
        },
    },
    "correlate_signals": {
        "description": "Correlate excursion, telemetry, lot, and maintenance evidence.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "excursion": {"type": "object"},
                "telemetry": {"type": "object"},
                "lots": {"type": "object"},
                "maintenance": {"type": "object"},
            },
            "required": ["excursion", "telemetry", "lots", "maintenance"],
        },
    },
    "recommend_actions": {
        "description": "Generate deterministic operational actions from correlated evidence.",
        "inputSchema": {
            "type": "object",
            "properties": {"correlation": {"type": "object"}},
            "required": ["correlation"],
        },
    },
    "summarize_findings": {
        "description": "Summarize excursion evidence and produce an operational recommendation.",
        "inputSchema": {
            "type": "object",
            "properties": {"data": {"type": "object"}},
            "required": ["data"],
        },
    },
    "run_yield_excursion_workflow": {
        "description": "Execute the full deterministic mocked yield excursion workflow.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tool_id": {"type": "string"},
                "time_range": {"type": "string"},
            },
            "required": ["tool_id", "time_range"],
        },
    },
}


async def call_tool(name: str, arguments: dict[str, Any]) -> Any:
    if name == "get_lot_data":
        return await get_lot_data(**arguments)
    if name == "get_yield_data":
        return await get_yield_data(**arguments)
    if name == "get_tool_telemetry":
        return await get_tool_telemetry(**arguments)
    if name == "get_maintenance_events":
        return await get_maintenance_events(**arguments)
    if name == "detect_excursion":
        return await detect_excursion(**arguments)
    if name == "correlate_signals":
        return await correlate_signals(**arguments)
    if name == "recommend_actions":
        return await recommend_actions(**arguments)
    if name == "summarize_findings":
        return await summarize_findings(**arguments)
    if name == "run_yield_excursion_workflow":
        steps = [
            ("get_lot_data", get_lot_data, {"tool_id": "$tool_id", "time_range": "$time_range"}),
            ("get_yield_data", get_yield_data, {"tool_id": "$tool_id", "time_range": "$time_range"}),
            ("get_tool_telemetry", get_tool_telemetry, {"tool_id": "$tool_id", "time_range": "$time_range"}),
            (
                "get_maintenance_events",
                get_maintenance_events,
                {"tool_id": "$tool_id", "time_range": "$time_range"},
            ),
            ("detect_excursion", detect_excursion, {"yield_data": "$get_yield_data.output"}),
            (
                "correlate_signals",
                correlate_signals,
                {
                    "excursion": "$detect_excursion.output",
                    "telemetry": "$get_tool_telemetry.output",
                    "lots": "$get_lot_data.output",
                    "maintenance": "$get_maintenance_events.output",
                },
            ),
            ("recommend_actions", recommend_actions, {"correlation": "$correlate_signals.output"}),
            ("summarize_findings", summarize_findings, {"data": "$correlate_signals.output"}),
        ]
        outputs: dict[str, Any] = {}
        executed: list[dict[str, Any]] = []
        for step_name, fn, params_template in steps:
            params = resolve_params(params_template, arguments, outputs)
            output = await fn(**params)
            outputs[step_name] = output
            executed.append({"step": step_name, "params": params, "output": output})
        return {"steps": executed, "summary": outputs["summarize_findings"]["summary"]}
    raise ValueError(f"Unknown tool: {name}")


def response(message_id: Any, result: Any = None, error: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = {"jsonrpc": "2.0", "id": message_id}
    if error:
        payload["error"] = error
    else:
        payload["result"] = result
    return payload


async def handle(message: dict[str, Any]) -> dict[str, Any] | None:
    method = message.get("method")
    message_id = message.get("id")
    try:
        if method == "initialize":
            return response(
                message_id,
                {
                    "protocolVersion": "2024-11-05",
                    "serverInfo": {"name": "agent-replay-lab-mcp", "version": "0.1.0"},
                    "capabilities": {"tools": {}},
                },
            )
        if method == "notifications/initialized":
            return None
        if method == "tools/list":
            return response(
                message_id,
                {
                    "tools": [
                        {"name": name, **definition}
                        for name, definition in TOOLS.items()
                    ]
                },
            )
        if method == "tools/call":
            params = message.get("params", {})
            result = await call_tool(params["name"], params.get("arguments", {}))
            return response(
                message_id,
                {"content": [{"type": "text", "text": json.dumps(result, indent=2, default=str)}]},
            )
        return response(message_id, error={"code": -32601, "message": f"Method not found: {method}"})
    except Exception as exc:
        return response(message_id, error={"code": -32000, "message": str(exc)})


async def main() -> None:
    while line := await asyncio.to_thread(sys.stdin.readline):
        if not line.strip():
            continue
        outgoing = await handle(json.loads(line))
        if outgoing is not None:
            print(json.dumps(outgoing), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
