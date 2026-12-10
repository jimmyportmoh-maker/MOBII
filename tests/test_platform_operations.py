import pytest
from fastapi import HTTPException

from app.platform_operations import (
    APIUsage, WebhookDestination, WebhookAttempt, CircuitState,
    ReconciliationRun, _safe_webhook_url,
)


def test_platform_operations_tables_register():
    from app.db import Base
    expected = {
        "platform_api_usage", "platform_webhook_destinations",
        "platform_webhook_attempts", "platform_circuit_states",
        "platform_reconciliation_runs",
    }
    assert expected.issubset(set(Base.metadata.tables))


@pytest.mark.parametrize("url", [
    "http://example.com/hook",
    "https://localhost/hook",
    "https://127.0.0.1/hook",
])
def test_webhook_destination_rejects_non_https_or_local_urls(url):
    with pytest.raises(HTTPException):
        _safe_webhook_url(url)
