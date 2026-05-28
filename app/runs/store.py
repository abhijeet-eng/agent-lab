from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from app.agents.schemas import RunEvent, RunRecord
from app.db.database import Database


FINAL_STATES = {"completed", "failed", "cancelled", "blocked"}


class RunStore:
    """Postgres-backed run store with an in-memory local fallback."""

    def __init__(self, db: Database):
        self.db = db
        self._runs: dict[str, RunRecord] = {}
        self._events: dict[str, list[RunEvent]] = defaultdict(list)

    async def create(self, run: RunRecord) -> RunRecord:
        now = datetime.now(timezone.utc)
        run.created_at = run.created_at or now
        run.updated_at = now
        self._runs[run.request_id] = run
        if self.db.pool:
            await self._upsert_postgres(run)
        return run

    async def update(self, request_id: str, **fields: Any) -> RunRecord | None:
        run = await self.get(request_id)
        if not run:
            return None
        data = run.model_dump()
        data.update(fields)
        data["updated_at"] = datetime.now(timezone.utc)
        if data.get("status") in FINAL_STATES and not data.get("completed_at"):
            data["completed_at"] = datetime.now(timezone.utc)
        updated = RunRecord(**data)
        self._runs[request_id] = updated
        if self.db.pool:
            await self._upsert_postgres(updated)
        return updated

    async def append_event(self, request_id: str, event_type: str, data: dict[str, Any]) -> RunEvent:
        sequence = len(self._events[request_id]) + 1
        event = RunEvent(request_id=request_id, sequence=sequence, event_type=event_type, data=data)
        self._events[request_id].append(event)
        if self.db.pool:
            async with self.db.pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO run_events(request_id, sequence, event_type, data, created_at)
                    VALUES($1, $2, $3, $4::jsonb, $5)
                    ON CONFLICT(request_id, sequence) DO NOTHING
                    """,
                    event.request_id,
                    event.sequence,
                    event.event_type,
                    json.dumps(event.data, default=str),
                    event.created_at,
                )
        return event

    async def get(self, request_id: str) -> RunRecord | None:
        if self.db.pool:
            async with self.db.pool.acquire() as conn:
                row = await conn.fetchrow("SELECT * FROM run_records WHERE request_id = $1", request_id)
            if row:
                run = self._row_to_run(row)
                self._runs[request_id] = run
                return run
        return self._runs.get(request_id)

    async def list(self, tenant_id: str | None = None, limit: int = 100) -> list[RunRecord]:
        if self.db.pool:
            async with self.db.pool.acquire() as conn:
                if tenant_id:
                    rows = await conn.fetch(
                        """
                        SELECT * FROM run_records
                        WHERE tenant_id = $1
                        ORDER BY updated_at DESC
                        LIMIT $2
                        """,
                        tenant_id,
                        limit,
                    )
                else:
                    rows = await conn.fetch(
                        "SELECT * FROM run_records ORDER BY updated_at DESC LIMIT $1",
                        limit,
                    )
            return [self._row_to_run(row) for row in rows]
        runs = list(self._runs.values())
        if tenant_id:
            runs = [run for run in runs if run.tenant_id == tenant_id]
        return sorted(runs, key=lambda run: run.updated_at, reverse=True)[:limit]

    async def events(self, request_id: str, after_sequence: int = 0) -> list[RunEvent]:
        if self.db.pool:
            async with self.db.pool.acquire() as conn:
                rows = await conn.fetch(
                    """
                    SELECT request_id, sequence, event_type, data, created_at
                    FROM run_events
                    WHERE request_id = $1 AND sequence > $2
                    ORDER BY sequence ASC
                    """,
                    request_id,
                    after_sequence,
                )
            return [RunEvent(**self._decode_event(row)) for row in rows]
        return [
            event for event in self._events.get(request_id, [])
            if event.sequence > after_sequence
        ]

    async def cancel(self, request_id: str, reason: str = "cancelled_by_user") -> RunRecord | None:
        await self.append_event(request_id, "run_cancelled", {"reason": reason})
        return await self.update(
            request_id,
            status="cancelled",
            blocked_reason=reason,
            recovery_guidance="Retry the run if the investigation is still needed.",
        )

    async def retry_from(self, request_id: str, new_request_id: str) -> RunRecord | None:
        previous = await self.get(request_id)
        if not previous:
            return None
        run = RunRecord(
            request_id=new_request_id,
            status="queued",
            query=previous.query,
            user_id=previous.user_id,
            tenant_id=previous.tenant_id,
            trace_id=previous.trace_id,
        )
        await self.create(run)
        await self.append_event(
            new_request_id,
            "run_retried",
            {"previous_request_id": request_id},
        )
        return run

    async def _upsert_postgres(self, run: RunRecord) -> None:
        async with self.db.pool.acquire() as conn:  # type: ignore[union-attr]
            await conn.execute(
                """
                INSERT INTO run_records(
                  request_id, status, query, user_id, tenant_id, trace_id, workflow_id, mode,
                  canonical_intent, prompt_understanding, replay_decision, request_contract,
                  workflow_snapshot, bound_params, partial_outputs, result, quality_report,
                  error, blocked_reason, failed_gates, recovery_guidance, created_at, updated_at, completed_at
                )
                VALUES(
                  $1, $2, $3, $4, $5, $6, $7, $8,
                  $9, $10::jsonb, $11::jsonb, $12::jsonb,
                  $13::jsonb, $14::jsonb, $15::jsonb, $16::jsonb, $17::jsonb,
                  $18::jsonb, $19, $20::jsonb, $21, $22, $23, $24
                )
                ON CONFLICT(request_id) DO UPDATE SET
                  status = EXCLUDED.status,
                  query = EXCLUDED.query,
                  user_id = EXCLUDED.user_id,
                  tenant_id = EXCLUDED.tenant_id,
                  trace_id = EXCLUDED.trace_id,
                  workflow_id = EXCLUDED.workflow_id,
                  mode = EXCLUDED.mode,
                  canonical_intent = EXCLUDED.canonical_intent,
                  prompt_understanding = EXCLUDED.prompt_understanding,
                  replay_decision = EXCLUDED.replay_decision,
                  request_contract = EXCLUDED.request_contract,
                  workflow_snapshot = EXCLUDED.workflow_snapshot,
                  bound_params = EXCLUDED.bound_params,
                  partial_outputs = EXCLUDED.partial_outputs,
                  result = EXCLUDED.result,
                  quality_report = EXCLUDED.quality_report,
                  error = EXCLUDED.error,
                  blocked_reason = EXCLUDED.blocked_reason,
                  failed_gates = EXCLUDED.failed_gates,
                  recovery_guidance = EXCLUDED.recovery_guidance,
                  updated_at = EXCLUDED.updated_at,
                  completed_at = EXCLUDED.completed_at
                """,
                run.request_id,
                run.status,
                run.query,
                run.user_id,
                run.tenant_id,
                run.trace_id,
                run.workflow_id,
                run.mode,
                run.canonical_intent,
                self._json(run.prompt_understanding),
                self._json(run.replay_decision),
                self._json(run.request_contract),
                self._json(run.workflow_snapshot),
                self._json(run.bound_params),
                self._json(run.partial_outputs),
                self._json(run.result),
                self._json(run.quality_report),
                self._json(run.error),
                run.blocked_reason,
                self._json(run.failed_gates),
                run.recovery_guidance,
                run.created_at,
                run.updated_at,
                run.completed_at,
            )

    def _row_to_run(self, row: Any) -> RunRecord:
        return RunRecord(
            request_id=row["request_id"],
            status=row["status"],
            query=row["query"],
            user_id=row["user_id"],
            tenant_id=row["tenant_id"],
            trace_id=row["trace_id"],
            workflow_id=row["workflow_id"],
            mode=row["mode"],
            canonical_intent=row["canonical_intent"],
            prompt_understanding=self._decode(row["prompt_understanding"]),
            replay_decision=self._decode(row["replay_decision"]),
            request_contract=self._decode(row["request_contract"]),
            workflow_snapshot=self._decode(row["workflow_snapshot"]),
            bound_params=self._decode(row["bound_params"]) or {},
            partial_outputs=self._decode(row["partial_outputs"]) or {},
            result=self._decode(row["result"]),
            quality_report=self._decode(row["quality_report"]),
            error=self._decode(row["error"]),
            blocked_reason=row["blocked_reason"],
            failed_gates=self._decode(row["failed_gates"]) or [],
            recovery_guidance=row["recovery_guidance"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            completed_at=row["completed_at"],
        )

    def _decode_event(self, row: Any) -> dict[str, Any]:
        return {
            "request_id": row["request_id"],
            "sequence": row["sequence"],
            "event_type": row["event_type"],
            "data": self._decode(row["data"]) or {},
            "created_at": row["created_at"],
        }

    @staticmethod
    def _json(value: Any) -> str:
        return json.dumps(value, default=str)

    @staticmethod
    def _decode(value: Any) -> Any:
        if value is None:
            return None
        return json.loads(value) if isinstance(value, str) else value
