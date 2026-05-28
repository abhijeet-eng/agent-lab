from __future__ import annotations

import re
from typing import Any

from app.agents.schemas import CanonicalIntent


TOOL_RE = re.compile(r"\btool\s+([A-Za-z]\d+)\b|\b([A-Za-z]\d{2,})\b", re.IGNORECASE)
TIME_RE = re.compile(r"last\s+(\d+)\s+(hours|hour|days|day|weeks|week)", re.IGNORECASE)


class IntentCanonicalizer:
    async def canonicalize(self, query: str) -> CanonicalIntent:
        q = " ".join(query.strip().split())
        lowered = q.lower()
        workflow_type = "yield_excursion_analysis" if "yield" in lowered else "factory_investigation"
        params: dict[str, Any] = {}

        tool_match = TOOL_RE.search(q)
        if tool_match:
            params["tool_id"] = (tool_match.group(1) or tool_match.group(2)).upper()

        time_match = TIME_RE.search(q)
        if time_match:
            amount = int(time_match.group(1))
            unit = time_match.group(2).lower()
            params["time_range"] = f"last {amount} {unit}"

        canonical_intent = workflow_type.replace("_", " ")
        if workflow_type == "yield_excursion_analysis":
            canonical_intent = "analyze yield excursion for tool over time range"

        return CanonicalIntent(
            canonical_intent=canonical_intent,
            workflow_type=workflow_type,
            parameters=params,
        )
