"""Compare the auto-replenish schedules export with what the sandbox serves today.

The suppression list is built from the export. If the export is stale, schedules created
or ended since it was taken are missing, and the list is wrong in both directions.
"""

from dataclasses import dataclass

import pandas as pd

COLUMNS = [
    "schedule_id",
    "deal_id",
    "merchant_id",
    "start_date",
    "end_date",
    "cadence",
    "top_up_qty",
    "created_by",
]


@dataclass(frozen=True)
class ScheduleDiff:
    export_rows: int
    live_rows: int
    export_latest_start: str | None
    live_latest_start: str | None
    only_live: pd.DataFrame  # schedules the export doesn't have
    only_export: pd.DataFrame  # schedules the sandbox no longer serves
    end_date_changed: pd.DataFrame  # schedule_id, end_date_export, end_date_live


def from_api(rows: list[dict[str, object]]) -> pd.DataFrame:
    """API rows -> the export's shape: the same columns, strings, blank as missing."""
    df = pd.DataFrame.from_records(rows).reindex(columns=COLUMNS)
    return df.map(lambda v: None if v is None or v == "" or pd.isna(v) else str(v))


def compare(export: pd.DataFrame, live: pd.DataFrame) -> ScheduleDiff:
    export_ids = set(export["schedule_id"])
    live_ids = set(live["schedule_id"])
    both = export.merge(live, on="schedule_id", suffixes=("_export", "_live"))
    changed = both[both["end_date_export"].fillna("") != both["end_date_live"].fillna("")]
    return ScheduleDiff(
        export_rows=len(export),
        live_rows=len(live),
        export_latest_start=export["start_date"].max() if len(export) else None,
        live_latest_start=live["start_date"].max() if len(live) else None,
        only_live=live[~live["schedule_id"].isin(export_ids)].reset_index(drop=True),
        only_export=export[~export["schedule_id"].isin(live_ids)].reset_index(drop=True),
        end_date_changed=changed[["schedule_id", "end_date_export", "end_date_live"]].reset_index(
            drop=True
        ),
    )
