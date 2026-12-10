"""Operational health endpoints for load balancers and deployment checks.

Liveness reports that the process is serving requests. Readiness checks mandatory
runtime dependencies without exposing connection strings or internal exceptions.
"""
import os

from fastapi import APIRouter, Response
from sqlalchemy import text

from .db import engine

router = APIRouter(tags=["health"])


@router.get("/health/live")
def liveness():
    return {"status": "alive"}


@router.get("/health/ready")
def readiness(response: Response):
    checks = {"database": "ok"}
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        checks["database"] = "unavailable"

    redis_url = os.getenv("REDIS_URL", "").strip()
    if redis_url:
        try:
            import redis
            client = redis.Redis.from_url(redis_url, socket_connect_timeout=2, socket_timeout=2)
            client.ping()
            checks["redis"] = "ok"
        except Exception:
            checks["redis"] = "unavailable"

    ready = all(value == "ok" for value in checks.values())
    if not ready:
        response.status_code = 503
    return {"status": "ready" if ready else "not_ready", "checks": checks}
