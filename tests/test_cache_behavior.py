import pytest

from app.cache.redis_client import Cache
from app.config import Settings


@pytest.mark.asyncio
async def test_cache_memory_fallback_round_trip():
    cache = Cache(Settings())
    await cache.set_json("request:1", {"status": "ok"})

    assert await cache.get_json("request:1") == {"status": "ok"}
    assert await cache.acquire_lock("abc") is True
    assert await cache.acquire_lock("abc") is False
