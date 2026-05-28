from __future__ import annotations

import json
from typing import Any

import redis.asyncio as redis

from app.config import Settings
from app.observability.metrics import CACHE_EVENTS


class Cache:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.client: redis.Redis | None = None
        self.memory: dict[str, Any] = {}

    async def connect(self) -> None:
        try:
            self.client = redis.from_url(self.settings.redis_url, decode_responses=True)
            await self.client.ping()
        except Exception:
            self.client = None

    async def close(self) -> None:
        if self.client:
            await self.client.aclose()

    async def get_json(self, key: str) -> Any | None:
        if self.client:
            raw = await self.client.get(key)
            if raw is not None:
                CACHE_EVENTS.labels("hit").inc()
                return json.loads(raw)
        elif key in self.memory:
            CACHE_EVENTS.labels("hit").inc()
            return self.memory[key]
        CACHE_EVENTS.labels("miss").inc()
        return None

    async def set_json(self, key: str, value: Any, ttl: int | None = None) -> None:
        if self.client:
            await self.client.set(key, json.dumps(value, default=str), ex=ttl or self.settings.cache_ttl_seconds)
        else:
            self.memory[key] = value

    async def acquire_lock(self, key: str, ttl: int = 60) -> bool:
        if self.client:
            return bool(await self.client.set(f"lock:{key}", "1", ex=ttl, nx=True))
        if key in self.memory:
            return False
        self.memory[key] = "locked"
        return True
