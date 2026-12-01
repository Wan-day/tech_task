"""Load the data pack and clean the known problems before any analysis.

Money columns are converted to integer pence on load (`*_pence`); the original
`*_gbp` float columns are dropped so nothing downstream sums floats.
"""

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import pandas as pd

# Priya's definition of a connected call, kept so results stay comparable with the memo.
CONNECTED_CALL_MIN_S = 120

# CRM sync replay: same row, new activity_id. Everything except the id identifies the row.
ACTIVITY_KEY = [
    "merchant_id",
    "sold_out_id",
    "activity_date",
    "type",
    "owner_id",
    "duration_s",
    "subject",
]

# CRM migration (Feb 2026): Deal Alert sends were written into the CRM as 1-3 s "calls"
# under one rep id. They are automation, not rep activity.
AUTOMATION_SUBJECTS = frozenset({"Deal Alert sent"})

# A sold_out Deal Alert counts as acting on a sold-out if sent within this many days after it.
ALERT_WINDOW_DAYS = 3


@dataclass(frozen=True)
class DataError:
    message: str


def to_pence(value: object) -> int | None:
    """'12.34' -> 1234. Blank -> None. Rounds half up to the penny (exports are already 2 dp)."""
    if value is None or (isinstance(value, float) and pd.isna(value)) or value == "":
        return None
    pounds = Decimal(str(value))
    return int((pounds * 100).quantize(Decimal("1"), rounding="ROUND_HALF_UP"))


def load_csv(data_dir: Path, name: str, money: tuple[str, ...] = ()) -> pd.DataFrame | DataError:
    """Read one data-pack file as strings; `money` columns become integer `*_pence` columns."""
    path = data_dir / name
    try:
        df = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])
    except FileNotFoundError:
        return DataError(f"{name}: not found in {data_dir}")
    except (pd.errors.ParserError, UnicodeDecodeError) as exc:
        return DataError(f"{name}: unreadable ({exc})")
    for col in money:
        if col not in df.columns:
            return DataError(f"{name}: missing column {col}")
        pence_col = col.removesuffix("_gbp") + "_pence"
        df[pence_col] = df[col].map(to_pence).astype("Int64")
        df = df.drop(columns=col)
    return df


def clean_activities(activities: pd.DataFrame) -> pd.DataFrame:
    """Drop sync-replay duplicates and automation rows logged as rep activity."""
    deduped = activities.drop_duplicates(subset=ACTIVITY_KEY, keep="first")
    return deduped[~deduped["subject"].isin(AUTOMATION_SUBJECTS)].copy()


def classify_sold_outs(sold_outs: pd.DataFrame, activities: pd.DataFrame) -> pd.Series:
    """called / attempted / left_alone per sold-out, from activity logged against its task.

    Pass cleaned activities; the memo used raw ones.
    """
    linked = activities[activities["sold_out_id"].notna()]
    duration = pd.to_numeric(linked["duration_s"], errors="coerce")
    connected = linked[(linked["type"] == "call") & (duration >= CONNECTED_CALL_MIN_S)]
    called = set(connected["sold_out_id"])
    touched = set(linked["sold_out_id"])

    def group(sold_out_id: str) -> str:
        if sold_out_id in called:
            return "called"
        if sold_out_id in touched:
            return "attempted"
        return "left_alone"

    return sold_outs["sold_out_id"].map(group).rename("group")


def schedule_active(sold_outs: pd.DataFrame, schedules: pd.DataFrame) -> pd.Series:
    """True when an auto-replenish schedule on the deal was running on the sold-out date.

    There is no flag for this in the export; it is a join on deal_id and date.
    A blank end_date means the schedule is still running. Dates are ISO strings.
    """
    joined = sold_outs[["sold_out_id", "deal_id", "sold_out_date"]].merge(
        schedules[["deal_id", "start_date", "end_date"]], on="deal_id"
    )
    running = (joined["start_date"] <= joined["sold_out_date"]) & (
        joined["end_date"].isna() | (joined["end_date"] >= joined["sold_out_date"])
    )
    covered = set(joined.loc[running, "sold_out_id"])
    return sold_outs["sold_out_id"].isin(covered).rename("schedule_active")


def alert_sent(sold_outs: pd.DataFrame, alerts: pd.DataFrame) -> pd.Series:
    """True when a sold_out Deal Alert went to the deal within ALERT_WINDOW_DAYS of the sold-out."""
    sends = alerts[alerts["alert_type"] == "sold_out"][["deal_id", "sent_date"]]
    joined = sold_outs[["sold_out_id", "deal_id", "sold_out_date"]].merge(sends, on="deal_id")
    days = (pd.to_datetime(joined["sent_date"]) - pd.to_datetime(joined["sold_out_date"])).dt.days
    hit = set(joined.loc[(days >= 0) & (days <= ALERT_WINDOW_DAYS), "sold_out_id"])
    return sold_outs["sold_out_id"].isin(hit).rename("alert_sent")
