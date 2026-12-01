"""What a rep should do about one sold-out, and roughly what it is worth.

Value of a call = band GP per connected call x chance this merchant picks up - rep time.
The band figures come from results/restock_analysis.md (sold-outs with no schedule,
called minus left alone, 30-day GP). Refund risk is not modelled yet (see README).
"""

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from desk.money import Money, MoneyError, format_whole, gbp, scale, subtract


class Action(StrEnum):
    CALL = "call"
    EMAIL = "email"
    SKIP_AUTOMATED = "skip_automated"
    NOT_WORTH_A_CALL = "not_worth_a_call"
    DO_NOT_CONTACT = "do_not_contact"
    HOLDOUT = "holdout"  # set by the rep page for held-out merchants, never by suggest()
    CHECK_NOTES = "check_notes"  # set by the rep page when recent notes say don't, ditto


@dataclass(frozen=True)
class ValueModel:
    gp_per_connected_call: dict[str, Money]
    rep_cost_per_hour: Money
    minutes_per_task: int
    # Below this chance of picking up, a valuable merchant gets an email instead of a call.
    low_connect_chance: Decimal
    max_failed_attempts: int

    def rep_cost_per_task(self) -> Money:
        return scale(self.rep_cost_per_hour, Decimal(self.minutes_per_task) / 60)


DEFAULT_MODEL = ValueModel(
    gp_per_connected_call={  # restock_analysis.md, section 3
        "A": gbp(2315),
        "B": gbp(966),
        "C": gbp(442),
        "D": gbp(225),
    },
    # PLACEHOLDER: no loaded hourly cost. Neither Dan nor Priya has one; cut (see README).
    rep_cost_per_hour=gbp(2500),
    # Routing's planning slot (routing/config/routing.json). Logged talk time on restock
    # tasks averages 7.6 min; the rest is dialling, notes and logging. Not timed directly.
    minutes_per_task=12,
    low_connect_chance=Decimal("0.5"),  # PLACEHOLDER, judgement call
    max_failed_attempts=3,  # routing/config/routing.json
)


@dataclass(frozen=True)
class SoldOut:
    sold_out_id: str
    merchant_id: str
    size_band: str
    do_not_contact: bool
    schedule_active: bool
    connect_chance: Decimal
    failed_attempts: int = 0


@dataclass(frozen=True)
class Suggestion:
    sold_out_id: str
    action: Action
    reason: str
    value_if_connected: Money | None = None
    expected_net: Money | None = None


@dataclass(frozen=True)
class RestockError:
    sold_out_id: str
    message: str


def suggest(sold_out: SoldOut, model: ValueModel = DEFAULT_MODEL) -> Suggestion | RestockError:
    sid = sold_out.sold_out_id
    if sold_out.do_not_contact:
        return Suggestion(sid, Action.DO_NOT_CONTACT, "Merchant is marked do not contact.")
    if sold_out.failed_attempts >= model.max_failed_attempts:
        return Suggestion(
            sid,
            Action.DO_NOT_CONTACT,
            f"Paused after {sold_out.failed_attempts} failed attempts.",
        )
    if sold_out.schedule_active:
        return Suggestion(
            sid,
            Action.SKIP_AUTOMATED,
            "Auto-replenish is running on this deal. These restock without a call"
            " almost every time.",
        )
    value = model.gp_per_connected_call.get(sold_out.size_band)
    if value is None:
        return RestockError(sid, f"unknown size band {sold_out.size_band!r}")
    if not Decimal(0) <= sold_out.connect_chance <= Decimal(1):
        return RestockError(sid, f"connect chance {sold_out.connect_chance} not in 0..1")

    cost = model.rep_cost_per_task()
    net = subtract(scale(value, sold_out.connect_chance), cost)
    net_if_connected = subtract(value, cost)
    if isinstance(net, MoneyError) or isinstance(net_if_connected, MoneyError):
        return RestockError(sid, "value and rep cost are in different currencies")

    pickup = f"{sold_out.connect_chance:.0%}"
    if net.pence > 0:
        reason = (
            f"Worth about {format_whole(net)}: calls to size-{sold_out.size_band} merchants add"
            f" {format_whole(value)} when they connect, this merchant picks up {pickup},"
            f" less {format_whole(cost)} of your time."
        )
        return Suggestion(sid, Action.CALL, reason, value, net)
    if sold_out.connect_chance < model.low_connect_chance and net_if_connected.pence > 0:
        reason = (
            f"Worth {format_whole(value)} if they pick up, but they pick up only {pickup}."
            " Email instead of calling."
        )
        return Suggestion(sid, Action.EMAIL, reason, value, net)
    reason = (
        f"A restock call to a size-{sold_out.size_band} merchant doesn't cover the rep time"
        f" it takes, with this merchant picking up {pickup}."
    )
    return Suggestion(sid, Action.NOT_WORTH_A_CALL, reason, value, net)
