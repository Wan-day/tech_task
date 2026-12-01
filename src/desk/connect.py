"""Chance a merchant picks up a restock call, from their own history and their band's.

Counted per restock task, not per dial (a task is one sold-out):
- tried by phone: the task has a call logged against it, or a "Left voicemail" note
  (voicemails are logged as notes, with no call row);
- connected: the task has a call of CONNECTED_CALL_MIN_S or more.
Emails are a different channel and are ignored.

Most merchants have only a few tried tasks (median 3), so their own rate is pulled
towards the band rate: (connected + PRIOR_WEIGHT x band rate) / (tried + PRIOR_WEIGHT).
A merchant with no history gets the band rate.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

import pandas as pd

from desk.data import CONNECTED_CALL_MIN_S

# How many tasks' worth of weight the band rate gets against the merchant's own record.
PRIOR_WEIGHT = 5
LOOKBACK_DAYS = 365
VOICEMAIL_SUBJECTS = frozenset({"Left voicemail"})


@dataclass(frozen=True)
class ConnectHistory:
    tried: int
    connected: int


def blended_chance(history: ConnectHistory, band_rate: Decimal) -> Decimal:
    """Merchant's pick-up rate pulled towards the band rate; rounded to 3 dp."""
    chance = (history.connected + PRIOR_WEIGHT * band_rate) / (history.tried + PRIOR_WEIGHT)
    return chance.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


def task_history(activities: pd.DataFrame, as_of: str) -> pd.DataFrame:
    """One row per restock task tried by phone in the lookback window: merchant_id, connected.

    Pass cleaned activities (see desk.data.clean_activities).
    """
    start = (pd.Timestamp(as_of) - pd.Timedelta(days=LOOKBACK_DAYS)).strftime("%Y-%m-%d")
    window = activities[
        activities["sold_out_id"].notna()
        & (activities["activity_date"] >= start)
        & (activities["activity_date"] < as_of)
    ]
    is_call = window["type"] == "call"
    phone = window[is_call | window["subject"].isin(VOICEMAIL_SUBJECTS)]
    duration = pd.to_numeric(phone["duration_s"], errors="coerce")
    phone = phone.assign(connected=is_call[phone.index] & (duration >= CONNECTED_CALL_MIN_S))
    return phone.groupby(["merchant_id", "sold_out_id"])["connected"].any().reset_index()


def connect_chances(
    activities: pd.DataFrame, merchants: pd.DataFrame, as_of: str
) -> dict[str, Decimal]:
    """Chance of pick-up for every merchant in `merchants`, keyed by merchant_id."""
    tasks = task_history(activities, as_of).merge(
        merchants[["merchant_id", "size_band"]], on="merchant_id"
    )
    band_counts = tasks.groupby("size_band")["connected"].agg(["sum", "size"])
    band_rates = {
        str(band): Decimal(int(row["sum"])) / Decimal(int(row["size"]))
        for band, row in band_counts.iterrows()
    }
    per_merchant = tasks.groupby("merchant_id")["connected"].agg(["sum", "size"])
    chances: dict[str, Decimal] = {}
    for merchant_id, band in zip(merchants["merchant_id"], merchants["size_band"], strict=True):
        band_rate = band_rates.get(band)
        if band_rate is None:
            continue  # no tried tasks anywhere in the band: no basis for a number
        if merchant_id in per_merchant.index:
            row = per_merchant.loc[merchant_id]
            history = ConnectHistory(tried=int(row["size"]), connected=int(row["sum"]))
        else:
            history = ConnectHistory(tried=0, connected=0)
        chances[merchant_id] = blended_chance(history, band_rate)
    return chances
