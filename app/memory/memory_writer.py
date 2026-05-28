from __future__ import annotations

from typing import Any

from app.agents.schemas import AskRequest, WorkflowTemplate
from app.memory.graphiti_client import GraphitiMemoryClient


class MemoryWriter:
    def __init__(self, memory: GraphitiMemoryClient):
        self.memory = memory

    async def record_execution(
        self,
        request_id: str,
        request: AskRequest,
        workflow: WorkflowTemplate,
        bound_params: dict[str, Any],
        result: dict[str, Any],
    ) -> None:
        tool_id = bound_params.get("tool_id", "unknown")
        outcome_id = f"outcome:{request_id}"
        await self.memory.upsert_entity("UserQuery", request_id, {"query": request.query, "user_id": request.user_id})
        await self.memory.upsert_entity("Workflow", workflow.workflow_id, {"type": workflow.workflow_type})
        await self.memory.upsert_entity("Tool", tool_id, {"tool_id": tool_id})
        await self.memory.upsert_entity("Outcome", outcome_id, {"summary": result.get("summary")})
        await self.memory.relate(f"Workflow:{workflow.workflow_id}", "analyzed", f"Tool:{tool_id}")
        await self.memory.relate(f"Workflow:{workflow.workflow_id}", "generated", f"Outcome:{outcome_id}")
        excursion = result.get("steps", {}).get("detect_excursion", {})
        if excursion.get("severity") not in {None, "none"}:
            excursion_id = f"excursion:{request_id}"
            await self.memory.upsert_entity("Excursion", excursion_id, excursion)
            await self.memory.relate(f"Tool:{tool_id}", "had", f"Excursion:{excursion_id}")
            await self.memory.relate(
                f"Excursion:{excursion_id}",
                "occurred_during",
                f"TimeRange:{bound_params.get('time_range', 'unknown')}",
            )
