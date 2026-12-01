import pandas as pd

from desk.holdout import held_out
from desk.suppression import COLUMNS, SOURCE, build_suppression_list, kept_back, stop_check


def schedules(*rows: tuple[str, str, str | None]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "schedule_id": f"AR-{i}",
                "deal_id": deal,
                "merchant_id": "M" + deal[1:].split("-")[0],
                "start_date": start,
                "end_date": end,
                "cadence": "weekly",
                "top_up_qty": "7",
                "created_by": "merchant_ops",
            }
            for i, (deal, start, end) in enumerate(rows)
        ]
    )


AS_OF = "2026-12-01"


def test_lists_schedules_that_outlive_the_freeze() -> None:
    result = build_suppression_list(
        schedules(
            ("D1-1", "2026-01-01", None),  # open-ended: listed
            ("D2-1", "2026-01-01", "2027-03-01"),  # ends after the freeze: listed
            ("D3-1", "2026-01-01", "2026-12-20"),  # ends in the freeze: left out
            ("D4-1", "2026-01-01", "2027-01-07"),  # ends on the last freeze day: left out
            ("D5-1", "2026-01-01", "2026-11-30"),  # already ended
            ("D6-1", "2026-12-02", None),  # not started yet
        ),
        AS_OF,
    )
    assert list(result.rows["deal_id"]) == ["D1-1", "D2-1"]
    assert result.running == 4
    assert result.ending_in_freeze == 2


def test_row_shape_matches_routing() -> None:
    result = build_suppression_list(schedules(("D1-1", "2026-01-01", None)), AS_OF)
    assert list(result.rows.columns) == COLUMNS
    row = result.rows.iloc[0]
    assert row["merchant_id"] == "M1"
    assert row["reason"] == "auto-replenish weekly, top-up 7"
    assert row["source"] == SOURCE
    assert row["added_on"] == AS_OF


def test_one_row_per_deal() -> None:
    result = build_suppression_list(
        schedules(("D1-1", "2026-03-01", None), ("D1-1", "2026-01-01", "2027-06-01")), AS_OF
    )
    assert list(result.rows["deal_id"]) == ["D1-1"]
    assert result.running == 1
    assert result.ending_in_freeze == 0


def test_kept_back_merchants_stay_off_the_list() -> None:
    result = build_suppression_list(
        schedules(("D1-1", "2026-01-01", None), ("D2-1", "2026-01-01", None)),
        AS_OF,
        keep_back=frozenset({"M2"}),
    )
    assert list(result.rows["deal_id"]) == ["D1-1"]
    assert result.kept_back == 1 and result.ending_in_freeze == 0


def test_keep_back_share_is_near_a_fifth_and_independent_of_the_call_holdout() -> None:
    ids = [f"M{n}" for n in range(10000, 13000)]
    back = {m for m in ids if kept_back(m)}
    assert 0.17 < len(back) / len(ids) < 0.23
    held = {m for m in ids if held_out(m)}
    assert 0.2 < len(back & held) / len(back) < 0.4  # about 30%: the two hashes don't line up


def outcomes(rows: list[tuple[str, str, str | None]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["deal_id", "sold_out_date", "restocked_date"])


def many(deal: str, n: int, restocked: int) -> list[tuple[str, str, str | None]]:
    return [(deal, "2026-12-07", "2026-12-15" if i < restocked else None) for i in range(n)]


def test_stop_check_floor_gap_and_waiting() -> None:
    on, later = "2026-12-07", "2026-12-28"
    ok = stop_check(outcomes(many("L", 40, 30) + many("K", 40, 32)), {"L"}, {"K"}, on, later)
    assert not ok.stop and ok.suppressed == 40 and ok.tasks_saved == 40
    floor = stop_check(outcomes(many("L", 10, 6)), {"L"}, {"K"}, on, later)
    assert floor.stop and "floor" in floor.why
    gap = stop_check(outcomes(many("L", 40, 28) + many("K", 40, 36)), {"L"}, {"K"}, on, later)
    assert gap.stop and "kept-back" in gap.why  # 70% against 90%
    small = stop_check(outcomes(many("L", 20, 14) + many("K", 20, 18)), {"L"}, {"K"}, on, later)
    assert not small.stop  # too few to compare yet
    early = stop_check(outcomes(many("L", 40, 0)), {"L"}, {"K"}, on, "2026-12-14")
    assert not early.stop and early.suppressed == 0 and early.tasks_saved == 40


def test_late_restock_does_not_count() -> None:
    late = outcomes([("L", "2026-12-07", "2026-12-25")] * 10)
    check = stop_check(late, {"L"}, set(), "2026-12-07", "2026-12-28")
    assert check.suppressed_restocked == 0.0 and check.stop
