from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.agents.schemas import ReplayVerifierResult, WorkflowTemplate


@dataclass(frozen=True)
class SimilarWorkflow:
    template: WorkflowTemplate
    score: float


@dataclass(frozen=True)
class ReplayDecision:
    should_replay: bool
    reason: str
    similarity_score: float
    template: WorkflowTemplate | None = None
    candidate_score: float = 0.0
    contract_match: bool = False
    failed_gates: tuple[str, ...] = ()
    verifier_result: ReplayVerifierResult | None = None
    details: dict[str, Any] | None = None

    @property
    def replay_allowed(self) -> bool:
        return self.should_replay
