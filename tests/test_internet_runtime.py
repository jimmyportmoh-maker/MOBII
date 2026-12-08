import pytest
from fastapi import HTTPException
from types import SimpleNamespace

from app import internet_runtime


def test_router_actions_fail_closed_by_default(monkeypatch):
    monkeypatch.delenv("MOBII_ROUTER_LIVE_ENABLED", raising=False)
    with pytest.raises(HTTPException) as exc:
        internet_runtime._router_request(
            SimpleNamespace(host="https://router.vpn.example"),
            None,
            "GET",
            "system/resource",
        )
    assert exc.value.status_code == 503


def test_router_management_rejects_plain_http(monkeypatch):
    monkeypatch.setenv("MOBII_ROUTER_LIVE_ENABLED", "true")
    with pytest.raises(HTTPException) as exc:
        internet_runtime._router_request(
            SimpleNamespace(host="http://192.168.88.1"),
            SimpleNamespace(encrypted_password="not-used"),
            "GET",
            "system/resource",
        )
    assert exc.value.status_code == 400


def test_subscription_models_are_registered():
    assert "internet_subscriptions" in internet_runtime.Base.metadata.tables
    assert "internet_checkouts" in internet_runtime.Base.metadata.tables
    assert "internet_usage_samples" in internet_runtime.Base.metadata.tables
