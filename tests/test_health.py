from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import health


def test_liveness_is_independent_of_dependencies():
    app = FastAPI()
    app.include_router(health.router)
    response = TestClient(app).get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


def test_readiness_checks_database(monkeypatch):
    class Connection:
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def execute(self, statement): return 1

    class Engine:
        def connect(self): return Connection()

    monkeypatch.setattr(health, "engine", Engine())
    monkeypatch.delenv("REDIS_URL", raising=False)
    app = FastAPI()
    app.include_router(health.router)
    response = TestClient(app).get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"database": "ok"}}


def test_readiness_fails_closed_when_database_is_down(monkeypatch):
    class Engine:
        def connect(self):
            raise RuntimeError("private database details")

    monkeypatch.setattr(health, "engine", Engine())
    monkeypatch.delenv("REDIS_URL", raising=False)
    app = FastAPI()
    app.include_router(health.router)
    response = TestClient(app).get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "checks": {"database": "unavailable"}}
