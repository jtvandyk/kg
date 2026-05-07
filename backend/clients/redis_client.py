from __future__ import annotations
import os
import redis.asyncio as redis

_r: redis.Redis | None = None


def get() -> redis.Redis:
    global _r
    if _r is None:
        _r = redis.from_url(
            os.environ["REDIS_URL"],
            password=os.environ.get("REDIS_PASSWORD", ""),
            ssl=True,
            decode_responses=True,
        )
    return _r
