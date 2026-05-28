from __future__ import annotations

import hashlib
import statistics
from datetime import datetime, timezone
from typing import Any

from app.agents.schemas import ToolContract


TOOL_VERSION = "mock-fab-tools-v1"


def _stable_seed(*parts: str) -> int:
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
    return int(digest[:8], 16)


async def get_lot_data(tool_id: str, time_range: str) -> dict[str, Any]:
    seed = _stable_seed(tool_id, time_range, "lots")
    lots = []
    for idx in range(8):
        lot_id = f"L{tool_id[-3:]}-{idx + 1:03d}"
        wafer_count = 24 + ((seed + idx) % 3)
        risk = ["low", "medium", "high"][(seed + idx) % 3]
        lots.append(
            {
                "lot_id": lot_id,
                "tool_id": tool_id,
                "wafer_count": wafer_count,
                "recipe": f"ETCH-{(seed + idx) % 5 + 1}",
                "risk_band": risk,
                "product": f"ASIC-{(seed + idx) % 4 + 1}",
                "route": f"R{(seed + idx) % 3 + 1}",
                "started_at_bucket": idx - 1,
                "completed_at_bucket": idx,
            }
        )
    return {"tool_id": tool_id, "time_range": time_range, "lots": lots}


async def get_yield_data(tool_id: str, time_range: str) -> dict[str, Any]:
    seed = _stable_seed(tool_id, time_range, "yield")
    baseline = 94.5 - (seed % 7) * 0.4
    points = []
    for idx in range(12):
        drift = ((seed >> (idx % 8)) % 5) * 0.22
        excursion = 4.2 if idx in {8, 9} and seed % 2 == 0 else 0.0
        points.append(
            {
                "bucket": idx,
                "yield_pct": round(baseline - drift - excursion, 2),
                "defect_density": round(0.12 + drift / 10 + excursion / 15, 3),
            }
        )
    return {"tool_id": tool_id, "time_range": time_range, "points": points}


async def get_tool_telemetry(tool_id: str, time_range: str) -> dict[str, Any]:
    seed = _stable_seed(tool_id, time_range, "telemetry")
    sensors = []
    for idx in range(12):
        chamber_pressure = 38 + ((seed >> (idx % 7)) % 8) * 0.7
        rf_power = 1200 + ((seed + idx * 11) % 80)
        temperature = 64 + ((seed >> (idx % 5)) % 9) * 0.45
        endpoint_offset = ((seed + idx * 5) % 13) - 6
        sensors.append(
            {
                "bucket": idx,
                "chamber_pressure_mtor": round(chamber_pressure, 2),
                "rf_power_w": rf_power,
                "electrode_temp_c": round(temperature, 2),
                "endpoint_offset_ms": endpoint_offset,
            }
        )
    return {"tool_id": tool_id, "time_range": time_range, "sensors": sensors}


async def get_maintenance_events(tool_id: str, time_range: str) -> dict[str, Any]:
    seed = _stable_seed(tool_id, time_range, "maintenance")
    events = [
        {
            "event_id": f"PM-{tool_id}-{seed % 1000}",
            "bucket": max(0, (seed % 5) - 1),
            "type": "wet_clean",
            "technician": f"tech-{seed % 17:02d}",
            "notes": "Post-clean seasoning completed within control limits.",
        },
        {
            "event_id": f"AL-{tool_id}-{(seed >> 3) % 1000}",
            "bucket": 8,
            "type": "chamber_pressure_alarm" if seed % 2 == 0 else "endpoint_drift_alarm",
            "technician": "system",
            "notes": "Transient alarm observed during high mix lot transition.",
        },
    ]
    return {"tool_id": tool_id, "time_range": time_range, "events": events}


async def detect_excursion(yield_data: dict[str, Any]) -> dict[str, Any]:
    yields = [p["yield_pct"] for p in yield_data["points"]]
    mean = statistics.mean(yields)
    stdev = statistics.pstdev(yields) or 1.0
    excursions = [
        {**point, "z_score": round((mean - point["yield_pct"]) / stdev, 2)}
        for point in yield_data["points"]
        if (mean - point["yield_pct"]) / stdev >= 1.5
    ]
    severity = "high" if len(excursions) >= 2 else "medium" if excursions else "none"
    return {
        "tool_id": yield_data["tool_id"],
        "time_range": yield_data["time_range"],
        "mean_yield_pct": round(mean, 2),
        "severity": severity,
        "excursions": excursions,
    }


async def correlate_signals(
    excursion: dict[str, Any],
    telemetry: dict[str, Any],
    lots: dict[str, Any],
    maintenance: dict[str, Any],
) -> dict[str, Any]:
    excursion_buckets = {point["bucket"] for point in excursion.get("excursions", [])}
    telemetry_hits = [
        row
        for row in telemetry.get("sensors", [])
        if row["bucket"] in excursion_buckets
        or abs(row.get("endpoint_offset_ms", 0)) >= 5
        or row.get("chamber_pressure_mtor", 0) > 42
    ]
    impacted_lots = [
        lot
        for lot in lots.get("lots", [])
        if lot["completed_at_bucket"] in excursion_buckets or lot["risk_band"] == "high"
    ]
    related_events = [
        event
        for event in maintenance.get("events", [])
        if event["bucket"] in excursion_buckets or "alarm" in event["type"]
    ]
    likely_driver = "endpoint drift and pressure instability" if telemetry_hits else "yield-only anomaly"
    confidence = min(0.96, 0.45 + 0.12 * len(telemetry_hits) + 0.08 * len(related_events))
    return {
        "tool_id": excursion["tool_id"],
        "time_range": excursion["time_range"],
        "severity": excursion["severity"],
        "excursions": excursion.get("excursions", []),
        "likely_driver": likely_driver,
        "confidence": round(confidence, 2),
        "impacted_lots": impacted_lots,
        "telemetry_evidence": telemetry_hits,
        "maintenance_context": related_events,
    }


async def recommend_actions(correlation: dict[str, Any]) -> dict[str, Any]:
    actions = [
        {
            "priority": "P0",
            "owner": "process_engineering",
            "action": "Hold impacted high-risk lots pending disposition.",
        },
        {
            "priority": "P1",
            "owner": "equipment_engineering",
            "action": "Inspect chamber pressure control loop and endpoint trace alignment.",
        },
        {
            "priority": "P1",
            "owner": "manufacturing",
            "action": "Route next qualification lot through golden recipe comparison.",
        },
    ]
    if correlation["confidence"] < 0.6:
        actions.append(
            {
                "priority": "P2",
                "owner": "yield_engineering",
                "action": "Collect additional metrology before tool down decision.",
            }
        )
    return {
        "tool_id": correlation["tool_id"],
        "time_range": correlation["time_range"],
        "actions": actions,
        "hold_lots": [lot["lot_id"] for lot in correlation.get("impacted_lots", [])],
    }


async def summarize_findings(data: dict[str, Any]) -> dict[str, Any]:
    excursions = data.get("excursions", [])
    actions = data.get("actions", [])
    driver = data.get("likely_driver")
    recommendation = (
        "Hold affected lots, inspect chamber kit, compare recipe drift against golden run, and review telemetry correlations."
        if excursions or actions
        else "No excursion detected; continue routine monitoring."
    )
    summary = f"{data['tool_id']} {data['time_range']}: severity={data['severity']}, excursions={len(excursions)}."
    if driver:
        summary = f"{summary} likely_driver={driver}, confidence={data.get('confidence')}."
    return {
        "summary": summary,
        "recommendation": recommendation,
        "actions": actions,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "evidence": data,
    }


TOOL_REGISTRY = {
    "get_lot_data": get_lot_data,
    "get_yield_data": get_yield_data,
    "get_tool_telemetry": get_tool_telemetry,
    "get_maintenance_events": get_maintenance_events,
    "detect_excursion": detect_excursion,
    "correlate_signals": correlate_signals,
    "recommend_actions": recommend_actions,
    "summarize_findings": summarize_findings,
}


TOOL_CONTRACTS = {
    "get_lot_data": ToolContract(
        tool_name="get_lot_data",
        version=TOOL_VERSION,
        evidence_type="lot_history",
        input_schema={"required": ["tool_id", "time_range"]},
        output_schema={"required": ["tool_id", "time_range", "lots"]},
        idempotency_key_fields=["tool_id", "time_range"],
    ),
    "get_yield_data": ToolContract(
        tool_name="get_yield_data",
        version=TOOL_VERSION,
        evidence_type="yield_timeseries",
        input_schema={"required": ["tool_id", "time_range"]},
        output_schema={"required": ["tool_id", "time_range", "points"]},
        idempotency_key_fields=["tool_id", "time_range"],
    ),
    "get_tool_telemetry": ToolContract(
        tool_name="get_tool_telemetry",
        version=TOOL_VERSION,
        evidence_type="tool_telemetry",
        input_schema={"required": ["tool_id", "time_range"]},
        output_schema={"required": ["tool_id", "time_range", "sensors"]},
        idempotency_key_fields=["tool_id", "time_range"],
    ),
    "get_maintenance_events": ToolContract(
        tool_name="get_maintenance_events",
        version=TOOL_VERSION,
        evidence_type="maintenance_events",
        input_schema={"required": ["tool_id", "time_range"]},
        output_schema={"required": ["tool_id", "time_range", "events"]},
        idempotency_key_fields=["tool_id", "time_range"],
    ),
    "detect_excursion": ToolContract(
        tool_name="detect_excursion",
        version=TOOL_VERSION,
        evidence_type="excursion_detection",
        input_schema={"required": ["yield_data"]},
        output_schema={"required": ["tool_id", "time_range", "severity", "excursions"]},
    ),
    "correlate_signals": ToolContract(
        tool_name="correlate_signals",
        version=TOOL_VERSION,
        evidence_type="signal_correlation",
        input_schema={"required": ["excursion", "telemetry", "lots", "maintenance"]},
        output_schema={"required": ["tool_id", "time_range", "severity", "likely_driver", "confidence"]},
    ),
    "recommend_actions": ToolContract(
        tool_name="recommend_actions",
        version=TOOL_VERSION,
        evidence_type="recommended_actions",
        input_schema={"required": ["correlation"]},
        output_schema={"required": ["tool_id", "time_range", "actions"]},
    ),
    "summarize_findings": ToolContract(
        tool_name="summarize_findings",
        version=TOOL_VERSION,
        evidence_type="summary",
        input_schema={"required": ["data"]},
        output_schema={"required": ["summary", "recommendation", "evidence"]},
    ),
}


def validate_contract_payload(tool_name: str, payload: dict[str, Any], direction: str) -> None:
    contract = TOOL_CONTRACTS[tool_name]
    schema = contract.input_schema if direction == "input" else contract.output_schema
    required = schema.get("required", [])
    missing = [field for field in required if field not in payload or payload.get(field) is None]
    if missing:
        raise ValueError(f"{tool_name} {direction} contract violation: missing {', '.join(missing)}")
