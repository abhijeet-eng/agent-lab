from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import asyncpg

from app.config import Settings


class Database:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.pool: asyncpg.Pool | None = None

    async def connect(self) -> None:
        try:
            self.pool = await asyncpg.create_pool(self.settings.database_url, min_size=1, max_size=5)
            await self.init_schema()
        except Exception:
            self.pool = None

    async def close(self) -> None:
        if self.pool:
            await self.pool.close()

    async def init_schema(self) -> None:
        if not self.pool:
            return
        schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
        async with self.pool.acquire() as conn:
            await conn.execute(schema)

    async def audit(self, request_id: str, workflow_id: str | None, event_type: str, payload: dict[str, Any]) -> None:
        if not self.pool:
            return
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO audit_events(request_id, workflow_id, event_type, payload)
                VALUES($1, $2, $3, $4::jsonb)
                """,
                request_id,
                workflow_id,
                event_type,
                json.dumps(payload),
            )
