"""Build the routing service's sold-out suppression list from auto-replenish schedules.

Rule: a deal is listed when a schedule on it is running on `as_of` and keeps running past
the freeze (no end date, or an end date after FREEZE_END). Routing reads the list only at
start of run and nothing may change it during the freeze, so a schedule that stops before
then would leave its deal with no task and no top-up. Those deals keep their tasks instead.

Deal Alert merchants are not listed: without a schedule, sold-outs that got an alert
restock about as often as those that didn't (results/restock_analysis.md, section 5).
"""

from dataclasses import dataclass

import pandas as pd

FREEZE_END = "2027-01-07"
SOURCE = "desk:auto_replenish"
COLUMNS = ["deal_id", "merchant_id", "reason", "source", "added_on"]


@dataclass(frozen=True)
class SuppressionList:
    rows: pd.DataFrame  # COLUMNS, one row per deal, sorted by deal_id
    running: int  # deals with a schedule running on as_of
    ending_in_freeze: int  # of those, left out because the schedule ends by FREEZE_END


def build_suppression_list(
    schedules: pd.DataFrame, as_of: str, freeze_end: str = FREEZE_END
) -> SuppressionList:
    running = schedules[
        (schedules["start_date"] <= as_of)
        & (schedules["end_date"].isna() | (schedules["end_date"] >= as_of))
    ]
    outlives = running[running["end_date"].isna() | (running["end_date"] > freeze_end)]
    # A deal can only be listed once; keep its earliest-starting qualifying schedule.
    chosen = outlives.sort_values(["deal_id", "start_date"]).drop_duplicates("deal_id")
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
        ending_in_freeze=len(running_deals - set(chosen["deal_id"])),
    )
