from pathlib import Path

import pandas as pd

from desk.data import (
    DataError,
    alert_sent,
    classify_sold_outs,
    clean_activities,
    load_csv,
    schedule_active,
    to_pence,
)


def activity(**overrides: str | None) -> dict[str, str | None]:
    row: dict[str, str | None] = {
        "activity_id": "A-1",
        "merchant_id": "M1",
        "sold_out_id": "SO-1",
        "activity_date": "2026-01-05",
        "type": "call",
        "owner_id": "R01",
        "duration_s": "300",
        "subject": "Restock call - cap raised",
    }
    row.update(overrides)
    return row


def sold_outs(*rows: tuple[str, str, str]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["sold_out_id", "deal_id", "sold_out_date"])


def test_to_pence() -> None:
    assert to_pence("12.34") == 1234
    assert to_pence("0.005") == 1
    assert to_pence("") is None
    assert to_pence(float("nan")) is None


def test_load_csv_converts_money_to_pence(tmp_path: Path) -> None:
    (tmp_path / "x.csv").write_text("id,gp_30d_after_gbp\nA,154.39\nB,\n")
    df = load_csv(tmp_path, "x.csv", money=("gp_30d_after_gbp",))
    assert not isinstance(df, DataError)
    assert list(df.columns) == ["id", "gp_30d_after_pence"]
    assert df["gp_30d_after_pence"].iloc[0] == 15439
    assert pd.isna(df["gp_30d_after_pence"].iloc[1])


def test_load_csv_returns_errors(tmp_path: Path) -> None:
    assert isinstance(load_csv(tmp_path, "missing.csv"), DataError)
    (tmp_path / "x.csv").write_text("id\nA\n")
    assert isinstance(load_csv(tmp_path, "x.csv", money=("gp_gbp",)), DataError)


def test_clean_drops_replayed_rows_and_automation() -> None:
    raw = pd.DataFrame(
        [
            activity(activity_id="A-1"),
            activity(activity_id="A-9"),  # sync replay: same row, new id
            activity(activity_id="A-2", duration_s="2", subject="Deal Alert sent"),
            activity(activity_id="A-3", activity_date="2026-01-06"),
        ]
    )
    assert list(clean_activities(raw)["activity_id"]) == ["A-1", "A-3"]


def test_classify_uses_connected_call_threshold() -> None:
    acts = pd.DataFrame(
        [
            activity(sold_out_id="SO-1", duration_s="120"),
            activity(sold_out_id="SO-2", duration_s="119", subject="No answer"),
            activity(sold_out_id="SO-3", type="email", duration_s=None),
            activity(sold_out_id=None, merchant_id="M4"),  # not logged against a task
        ]
    )
    so = sold_outs(
        ("SO-1", "D1", "2026-01-05"),
        ("SO-2", "D2", "2026-01-05"),
        ("SO-3", "D3", "2026-01-05"),
        ("SO-4", "D4", "2026-01-05"),
    )
    assert list(classify_sold_outs(so, acts)) == ["called", "attempted", "attempted", "left_alone"]


def test_schedule_active_on_sold_out_date() -> None:
    schedules = pd.DataFrame(
        [
            ("D1", "2026-01-01", None),  # still running
            ("D2", "2026-01-01", "2026-01-04"),  # ended the day before
            ("D3", "2026-01-05", "2026-01-05"),  # one-day schedule, same day
            ("D4", "2026-01-06", None),  # starts after
        ],
        columns=["deal_id", "start_date", "end_date"],
    )
    so = sold_outs(*[(f"SO-{i}", f"D{i}", "2026-01-05") for i in range(1, 6)])
    assert list(schedule_active(so, schedules)) == [True, False, True, False, False]


def test_alert_sent_within_window() -> None:
    alerts = pd.DataFrame(
        [
            ("D1", "2026-01-05", "sold_out"),
            ("D2", "2026-01-08", "sold_out"),
            ("D3", "2026-01-09", "sold_out"),  # 4 days later: outside window
            ("D4", "2026-01-05", "reminder"),
            ("D5", "2026-01-04", "sold_out"),  # before the sold-out
        ],
        columns=["deal_id", "sent_date", "alert_type"],
    )
    so = sold_outs(*[(f"SO-{i}", f"D{i}", "2026-01-05") for i in range(1, 6)])
    assert list(alert_sent(so, alerts)) == [True, True, False, False, False]
