"""Build the routing service's sold-out suppression list from auto-replenish schedules.

Rule: a deal is listed when a schedule on it is running on `as_of` and keeps running past
the freeze (no end date, or an end date after FREEZE_END). Routing reads the list only at
start of run and nothing may change it during the freeze, so a schedule that stops before
then would leave its deal with no task and no top-up. Those deals keep their tasks instead.

Deal Alert merchants are not listed: without a schedule, sold-outs that got an alert
restock about as often as those that didn't (results/restock_analysis.md, section 5).

Keep-back: 20% of merchants (a fixed hash, separate from the call holdout) stay off the list
and keep their tasks, so the change can be measured against them. The weekly stop check
compares the two: suppressed deals restocking within 14 days against kept-back ones.
"""

from dataclasses import dataclass
from decimal import Decimal

import pandas as pd

from desk.holdout import held_out

FREEZE_END = "2027-01-07"
SOURCE = "desk:auto_replenish"
COLUMNS = ["deal_id", "merchant_id", "reason", "source", "added_on"]

KEEP_BACK_SALT = "desk-suppression-keep-back-2026"
KEEP_BACK_SHARE = Decimal("0.20")

# Stop rule, checked every Monday from the switch-on date.
CHECK_DAYS = 14  # a sold-out counts once it is this many days old
STOP_FLOOR = 0.65  # suppressed deals restocked within 14 days; 76% is usual on scheduled deals
STOP_GAP = 0.10  # or this far below the kept-back deals...
MIN_COUNTED = 30  # ...once both groups have this many sold-outs counted


def kept_back(merchant_id: str) -> bool:
    return held_out(merchant_id, KEEP_BACK_SALT, KEEP_BACK_SHARE)


@dataclass(frozen=True)
class SuppressionList:
    rows: pd.DataFrame  # COLUMNS, one row per deal, sorted by deal_id
    running: int  # deals with a schedule running on as_of
    ending_in_freeze: int  # of those, left out because the schedule ends by FREEZE_END
    kept_back: int  # deals that qualify but stay off the list: their merchant is kept back


def build_suppression_list(
    schedules: pd.DataFrame,
    as_of: str,
    freeze_end: str = FREEZE_END,
    keep_back: frozenset[str] = frozenset(),
) -> SuppressionList:
    """keep_back: merchant ids whose deals stay off the list (see kept_back())."""
    running = schedules[
        (schedules["start_date"] <= as_of)
        & (schedules["end_date"].isna() | (schedules["end_date"] >= as_of))
    ]
    outlives = running[running["end_date"].isna() | (running["end_date"] > freeze_end)]
    # A deal can only be listed once; keep its earliest-starting qualifying schedule.
    qualifying = outlives.sort_values(["deal_id", "start_date"]).drop_duplicates("deal_id")
    chosen = qualifying[~qualifying["merchant_id"].isin(keep_back)]
    rows = pd.DataFrame(
        {
            "deal_id": chosen["deal_id"],
            "merchant_id": chosen["merchant_id"],
            "reason": "auto-replenish " + chosen["cadence"] + ", top-up " + chosen["top_up_qty"],
            "source": SOURCE,
            "added_on": as_of,
        },
        columns=COLUMNS,
    ).reset_index(drop=True)
    running_deals = set(running["deal_id"])
    return SuppressionList(
        rows=rows,
        running=len(running_deals),
        ending_in_freeze=len(running_deals - set(qualifying["deal_id"])),
        kept_back=len(qualifying) - len(chosen),
    )


@dataclass(frozen=True)
class StopCheck:
    counted_from: str  # sold-outs from the switch-on date...
    counted_to: str  # ...to as_of minus CHECK_DAYS
    suppressed: int  # sold-outs on listed deals, counted
    suppressed_restocked: float  # share restocked within CHECK_DAYS
    kept: int  # sold-outs on kept-back deals, counted
    kept_restocked: float
    tasks_saved: int  # sold-outs on listed deals since switch-on: tasks routing didn't make
    stop: bool
    why: str


def stop_check(
    sold_outs: pd.DataFrame,
    listed_deals: set[str],
    kept_back_deals: set[str],
    switched_on: str,
    as_of: str,
) -> StopCheck:
    """sold_outs: deal_id, sold_out_date, restocked_date (blank if not restocked)."""
    since = sold_outs[
        (sold_outs["sold_out_date"] >= switched_on) & (sold_outs["sold_out_date"] <= as_of)
    ]
    counted_to = (pd.Timestamp(as_of) - pd.Timedelta(days=CHECK_DAYS)).strftime("%Y-%m-%d")
    old_enough = since[since["sold_out_date"] <= counted_to]
    deadline = pd.to_datetime(old_enough["sold_out_date"]) + pd.Timedelta(days=CHECK_DAYS)
    restocked = pd.to_datetime(old_enough["restocked_date"]).le(deadline)

    def share(deals: set[str]) -> tuple[int, float]:
        mask = old_enough["deal_id"].isin(deals)
        n = int(mask.sum())
        return n, float(restocked[mask].mean()) if n else float("nan")

    n_sup, r_sup = share(listed_deals)
    n_kept, r_kept = share(kept_back_deals)
    stop, why = False, "no sold-outs on listed deals are 14 days old yet"
    if n_sup:
        why = f"{r_sup:.0%} of suppressed sold-outs restocked within {CHECK_DAYS} days"
        if r_sup < STOP_FLOOR:
            stop, why = True, why + f", below the {STOP_FLOOR:.0%} floor"
        elif n_sup >= MIN_COUNTED and n_kept >= MIN_COUNTED and r_sup < r_kept - STOP_GAP:
            stop = True
            why += f", more than {STOP_GAP:.0%} below kept-back deals ({r_kept:.0%})"
        else:
            why += " (within the rule)"
    return StopCheck(
        counted_from=switched_on,
        counted_to=counted_to,
        suppressed=n_sup,
        suppressed_restocked=r_sup,
        kept=n_kept,
        kept_restocked=r_kept,
        tasks_saved=int(since["deal_id"].isin(listed_deals).sum()),
        stop=stop,
        why=why,
    )
