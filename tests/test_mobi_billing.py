from decimal import Decimal
from app.billing import money

def test_money_rounds_to_two_decimal_places():
    assert money("12.345") == Decimal("12.35")

def test_money_keeps_zero_decimal_amount():
    assert money("100") == Decimal("100.00")

def test_money_rounds_half_up():
    assert money("0.005") == Decimal("0.01")

from fastapi import HTTPException
from app.billing import _normalize_ke_phone


def test_normalize_ke_phone_from_local_format():
    assert _normalize_ke_phone("0712345678") == "254712345678"


def test_normalize_ke_phone_from_country_code():
    assert _normalize_ke_phone("+254 712 345 678") == "254712345678"


def test_normalize_ke_phone_rejects_invalid_number():
    try:
        _normalize_ke_phone("12345")
    except HTTPException as exc:
        assert exc.status_code == 400
    else:
        raise AssertionError("Expected invalid phone number to be rejected")
