from decimal import Decimal

from desk.money import (
    Money,
    MoneyError,
    format_whole,
    gbp,
    round_pence,
    scale,
    subtract,
    whole_units,
)


def test_round_pence_is_half_up() -> None:
    assert round_pence(Decimal("1.5")) == 2
    assert round_pence(Decimal("1.49")) == 1
    assert round_pence(Decimal("-1.5")) == -2


def test_scale_by_probability() -> None:
    assert scale(gbp(2315), Decimal("0.843")) == gbp(1952)  # 1951.545 -> 1952
    assert scale(gbp(1000), Decimal("0")) == gbp(0)


def test_subtract_same_currency() -> None:
    assert subtract(gbp(1000), gbp(500)) == gbp(500)
    assert subtract(gbp(100), gbp(500)) == gbp(-400)


def test_subtract_refuses_mixed_currencies() -> None:
    assert isinstance(subtract(gbp(100), Money(100, "EUR")), MoneyError)


def test_whole_pounds_round_half_up_symmetric() -> None:
    assert whole_units(gbp(1250)) == 13
    assert whole_units(gbp(1249)) == 12
    assert whole_units(gbp(-250)) == -3
    assert format_whole(gbp(1250)) == "£13"
    assert format_whole(gbp(-250)) == "-£3"
    assert format_whole(Money(500, "EUR")) == "EUR 5"
