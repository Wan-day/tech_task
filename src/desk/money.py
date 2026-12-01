"""Money: integer pence plus a currency. No floats.

Rounding rules (tested in tests/test_money.py):
- Amounts are stored as whole pence.
- Multiplying by a rate (a `Decimal`, e.g. a probability) rounds half up to the penny.
- Shown to reps as whole pounds, rounded half up (£12.50 -> £13, -£2.50 -> -£3).
- Amounts in different currencies are never combined; that returns a `MoneyError`.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

GBP = "GBP"
SYMBOLS = {GBP: "£"}


@dataclass(frozen=True)
class MoneyError:
    message: str


@dataclass(frozen=True)
class Money:
    pence: int
    currency: str


def gbp(pence: int) -> Money:
    return Money(pence, GBP)


def round_pence(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def scale(amount: Money, factor: Decimal) -> Money:
    return Money(round_pence(amount.pence * factor), amount.currency)


def subtract(a: Money, b: Money) -> Money | MoneyError:
    if a.currency != b.currency:
        return MoneyError(f"cannot subtract {b.currency} from {a.currency}")
    return Money(a.pence - b.pence, a.currency)


def whole_units(amount: Money) -> int:
    """Pounds rounded half up, away from zero for negatives (symmetric)."""
    pounds = Decimal(abs(amount.pence)) / 100
    rounded = int(pounds.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return -rounded if amount.pence < 0 else rounded


def format_whole(amount: Money) -> str:
    units = whole_units(amount)
    symbol = SYMBOLS.get(amount.currency, amount.currency + " ")
    return f"-{symbol}{-units}" if units < 0 else f"{symbol}{units}"
