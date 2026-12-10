from decimal import Decimal
import pytest
from fastapi import HTTPException

from app.platform_foundations import (
    _money, _sha, LedgerAccount, LedgerJournal, LedgerLine,
    AuditEvent, FeatureFlag, DeveloperAPIKey, EventOutbox,
)


def test_money_rounds_to_two_decimal_places():
    assert _money("12.345") == Decimal("12.35")


@pytest.mark.parametrize("value", ["0", "-1", "NaN", "Infinity", "not-money"])
def test_money_rejects_non_positive_or_invalid_values(value):
    with pytest.raises(HTTPException):
        _money(value)


def test_hash_is_stable_and_sha256_sized():
    assert _sha("mobii-event") == _sha("mobii-event")
    assert len(_sha("mobii-event")) == 64


def test_platform_models_register_expected_tables():
    expected = {
        "platform_ledger_accounts",
        "platform_ledger_journals",
        "platform_ledger_lines",
        "platform_audit_events",
        "platform_feature_flags",
        "platform_api_keys",
        "platform_event_outbox",
        "platform_idempotency",
    }
    from app.db import Base
    assert expected.issubset(set(Base.metadata.tables))
