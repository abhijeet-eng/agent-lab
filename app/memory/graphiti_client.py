from __future__ import annotations

from app.memory.fallback_memory import FallbackGraphMemory


class GraphitiMemoryClient:
    """Graphiti-compatible interface with a local fallback for prototype use."""

    def __init__(self):
        self.fallback = FallbackGraphMemory()
        self.graphiti = None

    async def connect(self) -> None:
        try:
            import graphiti_core  # noqa: F401
        except Exception:
            self.graphiti = None

    async def upsert_entity(self, entity_type: str, entity_id: str, properties: dict) -> None:
        await self.fallback.upsert_entity(entity_type, entity_id, properties)

    async def relate(self, source: str, relationship: str, target: str, properties: dict | None = None) -> None:
        await self.fallback.relate(source, relationship, target, properties)
