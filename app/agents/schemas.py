from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    query: str
    user_id: str = "demo-user"


class CanonicalIntent(BaseModel):
    canonical_intent: str
    workflow_type: str
    parameters: dict[str, Any] = Field(default_factory=dict)


class PromptUnderstanding(BaseModel):
    intent_class: str
    objective: str
    requested_operation: str
    evidence_scope: list[str]
    output_type: str
    actionability: Literal["informational", "recommendation", "approval", "execution"] = "recommendation"
    risk_level: Literal["low", "medium", "high"] = "low"
    confidence: float = 0.0
    ambiguities: list[str] = Field(default_factory=list)
    should_clarify: bool = False


class ReplayContract(BaseModel):
    workflow_type: str
    intent_class: str
    objective: str
    required_evidence: list[str]
    required_tools: list[str]
    output_contract: str
    bindable_params: list[str]
    non_bindable_constraints: dict[str, Any] = Field(default_factory=dict)
    risk_tier: Literal["low", "medium", "high"] = "low"
    tool_version_policy: dict[str, str] = Field(default_factory=dict)


class ReplayVerifierResult(BaseModel):
    compatible: bool
    reason: str
    risk: Literal["low", "medium", "high"] = "low"
    failed_constraints: list[str] = Field(default_factory=list)


class AnswerQualityReport(BaseModel):
    grounded: bool
    evidence_sufficient: bool
    confidence: float
    missing_evidence: list[str] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class WorkflowStep(BaseModel):
    name: str
    tool: str
    params: dict[str, Any] = Field(default_factory=dict)


class WorkflowTemplate(BaseModel):
    workflow_id: str = Field(default_factory=lambda: f"wf_{uuid4().hex}")
    canonical_intent: str
    workflow_type: str
    required_params: list[str]
    steps: list[WorkflowStep]
    tool_versions: dict[str, str] = Field(default_factory=dict)
    validation_rules: dict[str, Any] = Field(default_factory=dict)
    replay_contract: ReplayContract | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_used_at: datetime | None = None
    success_count: int = 0
    failure_count: int = 0


class PlanOutput(BaseModel):
    workflow_type: str
    required_params: list[str]
    steps: list[WorkflowStep]
    validation_rules: dict[str, Any] = Field(default_factory=dict)


class ExecutionRequest(BaseModel):
    request_id: str
    query: str
    user_id: str
    workflow: WorkflowTemplate
    bound_params: dict[str, Any]


class AskResponse(BaseModel):
    request_id: str
    mode: Literal["planned", "replayed"]
    workflow_id: str
    canonical_intent: str
    similarity_score: float
    bound_params: dict[str, Any]
    result: dict[str, Any]
