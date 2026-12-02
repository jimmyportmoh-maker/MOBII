from decimal import Decimal
from app.billing import money

def test_money_rounds_to_two_decimal_places():
    assert money("12.345") == Decimal("12.35")

def test_money_keeps_zero_decimal_amount():
    assert money("100") == Decimal("100.00")

def test_money_rounds_half_up():
    assert money("0.005") == Decimal("0.01")
