from __future__ import annotations

from app.agents.llm_provider import LLMProvider
from app.agents.schemas import CanonicalIntent, PlanOutput


class YieldInvestigationAgent:
    def __init__(self, llm: LLMProvider):
        self.llm = llm

    async def plan(self, intent: CanonicalIntent) -> PlanOutput:
        return await self.llm.generate_structured_plan(intent)
