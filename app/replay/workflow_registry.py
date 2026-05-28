from __future__ import annotations

import json
from datetime import datetime, timezone

from app.agents.schemas import ReplayContract, WorkflowStep, WorkflowTemplate
from app.db.database import Database
from app.replay.models import SimilarWorkflow
from app.replay.similarity_search import cosine_similarity, deterministic_embedding, lexical_similarity


class WorkflowRegistry:
    def __init__(self, db: Database | None = None):
        self.db = db
        self._memory: dict[str, tuple[WorkflowTemplate, list[float]]] = {}

    async def store(self, template: WorkflowTemplate) -> WorkflowTemplate:
        embedding = deterministic_embedding(template.canonical_intent)
        template.updated_at = datetime.now(timezone.utc)
        self._memory[template.workflow_id] = (template, embedding)
        if self.db and self.db.pool:
            await self._store_postgres(template, embedding)
        return template

    async def list(self) -> list[WorkflowTemplate]:
        if self.db and self.db.pool:
            async with self.db.pool.acquire() as conn:
                rows = await conn.fetch("SELECT * FROM workflow_templates ORDER BY created_at DESC")
            return [self._row_to_template(row) for row in rows]
        return [item[0] for item in self._memory.values()]

    async def find_similar(self, canonical_intent: str) -> SimilarWorkflow | None:
        query_embedding = deterministic_embedding(canonical_intent)
        if self.db and self.db.pool:
            found = await self._find_postgres(canonical_intent, query_embedding)
            if found:
                return found
        best: SimilarWorkflow | None = None
        for template, embedding in self._memory.values():
            if template.approval_state != "active":
                continue
            score = max(
                cosine_similarity(query_embedding, embedding),
                lexical_similarity(canonical_intent, template.canonical_intent),
            )
            if best is None or score > best.score:
                best = SimilarWorkflow(template, float(score))
        return best

    async def mark_success(self, workflow_id: str) -> None:
        if workflow_id in self._memory:
            template, emb = self._memory[workflow_id]
            template.success_count += 1
            template.last_used_at = datetime.now(timezone.utc)
            self._memory[workflow_id] = (template, emb)
        if self.db and self.db.pool:
            async with self.db.pool.acquire() as conn:
                await conn.execute(
                    """
                    UPDATE workflow_templates
                    SET success_count = success_count + 1, last_used_at = now(), updated_at = now()
                    WHERE workflow_id = $1
                    """,
                    workflow_id,
                )

    async def mark_failure(self, workflow_id: str) -> None:
        if workflow_id in self._memory:
            template, emb = self._memory[workflow_id]
            template.failure_count += 1
            self._memory[workflow_id] = (template, emb)
        if self.db and self.db.pool:
            async with self.db.pool.acquire() as conn:
                await conn.execute(
                    "UPDATE workflow_templates SET failure_count = failure_count + 1, updated_at = now() WHERE workflow_id = $1",
                    workflow_id,
                )

    async def _store_postgres(self, template: WorkflowTemplate, embedding: list[float]) -> None:
        async with self.db.pool.acquire() as conn:  # type: ignore[union-attr]
            await conn.execute(
                """
                INSERT INTO workflow_templates(
                  workflow_id, canonical_intent, intent_embedding, workflow_type, required_params,
                  steps, tool_versions, validation_rules, replay_contract, approval_state, approved_by,
                  approved_at, policy_version, review_notes, created_at, updated_at, last_used_at,
                  success_count, failure_count
                )
                VALUES($1, $2, $3::vector, $4, $5::jsonb, $6::jsonb, $7::jsonb, $8::jsonb, $9::jsonb, $10, $11, $12, $13, $14, $15, $16, $17, $18, $19)
                ON CONFLICT (workflow_id) DO UPDATE SET
                  canonical_intent = EXCLUDED.canonical_intent,
                  intent_embedding = EXCLUDED.intent_embedding,
                  workflow_type = EXCLUDED.workflow_type,
                  required_params = EXCLUDED.required_params,
                  steps = EXCLUDED.steps,
                  tool_versions = EXCLUDED.tool_versions,
                  validation_rules = EXCLUDED.validation_rules,
                  replay_contract = EXCLUDED.replay_contract,
                  approval_state = EXCLUDED.approval_state,
                  approved_by = EXCLUDED.approved_by,
                  approved_at = EXCLUDED.approved_at,
                  policy_version = EXCLUDED.policy_version,
                  review_notes = EXCLUDED.review_notes,
                  updated_at = now()
                """,
                template.workflow_id,
                template.canonical_intent,
                "[" + ",".join(str(x) for x in embedding) + "]",
                template.workflow_type,
                json.dumps(template.required_params),
                json.dumps([s.model_dump() for s in template.steps]),
                json.dumps(template.tool_versions),
                json.dumps(template.validation_rules),
                json.dumps(template.replay_contract.model_dump(mode="json") if template.replay_contract else None),
                template.approval_state,
                template.approved_by,
                template.approved_at,
                template.policy_version,
                template.review_notes,
                template.created_at,
                template.updated_at,
                template.last_used_at,
                template.success_count,
                template.failure_count,
            )

    async def _find_postgres(self, canonical_intent: str, embedding: list[float]) -> SimilarWorkflow | None:
        async with self.db.pool.acquire() as conn:  # type: ignore[union-attr]
            row = await conn.fetchrow(
                """
                SELECT *, 1 - (intent_embedding <=> $1::vector) AS score
                FROM workflow_templates
                WHERE approval_state = 'active'
                ORDER BY intent_embedding <=> $1::vector
                LIMIT 1
                """,
                "[" + ",".join(str(x) for x in embedding) + "]",
            )
        if not row:
            return None
        template = self._row_to_template(row)
        score = max(float(row["score"]), lexical_similarity(canonical_intent, template.canonical_intent))
        return SimilarWorkflow(template, score)

    def _row_to_template(self, row) -> WorkflowTemplate:
        def decode(value):
            return json.loads(value) if isinstance(value, str) else value

        replay_contract = decode(row["replay_contract"]) if "replay_contract" in row else None
        return WorkflowTemplate(
            workflow_id=row["workflow_id"],
            canonical_intent=row["canonical_intent"],
            workflow_type=row["workflow_type"],
            required_params=decode(row["required_params"]),
            steps=[WorkflowStep(**s) for s in decode(row["steps"])],
            tool_versions=decode(row["tool_versions"]),
            validation_rules=decode(row["validation_rules"]),
            replay_contract=ReplayContract(**replay_contract) if replay_contract else None,
            approval_state=row["approval_state"] if "approval_state" in row else "active",
            approved_by=row["approved_by"] if "approved_by" in row else None,
            approved_at=row["approved_at"] if "approved_at" in row else None,
            policy_version=row["policy_version"] if "policy_version" in row else "replay-policy-v1",
            review_notes=row["review_notes"] if "review_notes" in row else None,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            last_used_at=row["last_used_at"],
            success_count=row["success_count"],
            failure_count=row["failure_count"],
        )

    async def update_approval_state(
        self,
        workflow_id: str,
        state: str,
        *,
        actor: str | None = None,
        notes: str | None = None,
        policy_version: str = "replay-policy-v1",
    ) -> WorkflowTemplate | None:
        template: WorkflowTemplate | None = None
        if workflow_id in self._memory:
            template, embedding = self._memory[workflow_id]
            template.approval_state = state  # type: ignore[assignment]
            template.approved_by = actor if state in {"approved", "active"} else template.approved_by
            template.approved_at = datetime.now(timezone.utc) if state in {"approved", "active"} else template.approved_at
            template.policy_version = policy_version
            template.review_notes = notes
            template.updated_at = datetime.now(timezone.utc)
            self._memory[workflow_id] = (template, embedding)
        if self.db and self.db.pool:
            async with self.db.pool.acquire() as conn:
                row = await conn.fetchrow(
                    """
                    UPDATE workflow_templates
                    SET approval_state = $2,
                        approved_by = CASE WHEN $2 IN ('approved', 'active') THEN $3 ELSE approved_by END,
                        approved_at = CASE WHEN $2 IN ('approved', 'active') THEN now() ELSE approved_at END,
                        policy_version = $4,
                        review_notes = $5,
                        updated_at = now()
                    WHERE workflow_id = $1
                    RETURNING *
                    """,
                    workflow_id,
                    state,
                    actor,
                    policy_version,
                    notes,
                )
            if row:
                template = self._row_to_template(row)
                self._memory[workflow_id] = (template, deterministic_embedding(template.canonical_intent))
        return template
