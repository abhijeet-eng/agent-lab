from __future__ import annotations

from collections import defaultdict
from typing import Any


class FallbackGraphMemory:
    def __init__(self):
        self.entities: dict[str, dict[str, Any]] = {}
        self.relationships: list[dict[str, Any]] = []
        self.by_type: dict[str, set[str]] = defaultdict(set)

    async def upsert_entity(self, entity_type: str, entity_id: str, properties: dict[str, Any]) -> None:
        key = f"{entity_type}:{entity_id}"
        self.entities[key] = {"type": entity_type, "id": entity_id, **properties}
        self.by_type[entity_type].add(key)

    async def relate(self, source: str, relationship: str, target: str, properties: dict[str, Any] | None = None) -> None:
        self.relationships.append(
            {"source": source, "relationship": relationship, "target": target, "properties": properties or {}}
        )
