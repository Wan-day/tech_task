from typing import Any

import numpy as np
import pandas as pd

from desk.holdout import END, START, guard, held_out, in_window, readout, suppression_rows
from desk.restock import Action
from desk.today import build_rows
from tests.test_app import history, sold_out

MERCHANTS = [f"M{n}" for n in range(10000, 13000)]


def test_assignment_is_fixed_and_near_the_share() -> None:
    first = [held_out(m) for m in MERCHANTS]
    assert first == [held_out(m) for m in MERCHANTS]
    assert 0.27 < sum(first) / len(first) < 0.33
    assert [held_out(m, salt="other") for m in MERCHANTS] != first


def test_window() -> None:
    assert in_window(START) and in_window(END)
    assert not in_window("2027-02-03") and not in_window("2027-03-18")


def test_suppression_rows_are_merchant_only_and_skip_do_not_contact() -> None:
    merchants = pd.DataFrame(
        {"merchant_id": MERCHANTS, "do_not_contact": ["1"] * 100 + ["0"] * 2900}
    )
    rows = suppression_rows(merchants)
    assert (rows["deal_id"] == "").all() and (rows["source"] == "desk:holdout").all()
    assert not set(rows["merchant_id"]) & set(MERCHANTS[:100])
    assert set(rows["merchant_id"]) == {m for m in MERCHANTS[100:] if held_out(m)}


def synthetic(effect: float, seed: int = 1) -> pd.DataFrame:
    """Six sold-outs per merchant; calls add `effect` £ for the call arm when connected."""
    rng = np.random.default_rng(seed)
    rows = []
    for m in MERCHANTS[:1500]:
        base = rng.gamma(2.0, 12.0)
        hold = held_out(m)
        for k in range(6):
            connected = (not hold) and rng.random() < 0.4
            rows.append(
                {
                    "merchant_id": m,
                    "size_band": "A" if int(m[1:]) % 2 else "B",
                    "sold_out_date": f"2027-02-{10 + k:02d}",
                    "schedule_active": k == 5,  # one scheduled sold-out each: left out
                    "connected": connected,
                    "restocked": rng.random() < 0.6,
                    "gp": max(0.0, base + rng.normal(0, 15)) + (effect if connected else 0.0),
                    "prior_gp": base + rng.normal(0, 5),
                }
            )
    return pd.DataFrame(rows)


def test_readout_recovers_a_known_effect() -> None:
    result = readout(synthetic(effect=20.0), n_boot=300)
    overall = result.gaps[0]
    assert overall.label == "all" and [g.label for g in result.gaps[1:]] == ["A", "B"]
    assert overall.n_call + overall.n_hold == 1500 * 5  # scheduled sold-outs left out
    assert overall.ci_low < 8.0 < overall.ci_high  # 20 x 40% connected
    assert result.per_connected_call is not None and 14 < result.per_connected_call < 26
    assert result.connected_hold == 0.0


def test_readout_reads_zero_when_nothing_differs() -> None:
    df = synthetic(effect=0.0)
    df["connected"] = np.random.default_rng(2).random(len(df)) < 0.4  # both arms called
    result = readout(df, n_boot=300)
    assert result.gaps[0].ci_low < 0 < result.gaps[0].ci_high
    assert result.per_connected_call is None  # no difference in calls: no ratio


def test_prior_gp_narrows_the_interval() -> None:
    df = synthetic(effect=20.0)
    plain = readout(df.drop(columns="prior_gp"), n_boot=300).gaps[0]
    adjusted = readout(df, n_boot=300).gaps[0]
    assert adjusted.ci_high - adjusted.ci_low < plain.ci_high - plain.ci_low


def test_rep_page_labels_held_out_merchants_only_during_the_holdout() -> None:
    hist = history()
    assert [m for m in ["M1", "M2", "M4"] if held_out(m)] == ["M4"]  # fixture sanity
    hist._chances[START] = hist._chances["2026-11-10"]
    during = {
        r.merchant_id: r
        for r in build_rows(
            [sold_out(n, m) for n, m in enumerate(["M1", "M2", "M4"], 1)], START, hist, {}
        )
    }
    for m, row in during.items():
        assert (row.action is Action.HOLDOUT) == (m == "M4")
        if row.action is Action.HOLDOUT:
            assert row.worth is None and "holdout" in row.reason
    before = build_rows([sold_out(1, "M1")], "2026-11-10", hist, {})
    assert before[0].action is not Action.HOLDOUT


def test_unadjusted_gap_is_reported_next_to_the_adjusted_one() -> None:
    df = synthetic(effect=20.0)
    overall = readout(df, n_boot=300).gaps[0]
    plain = readout(df.drop(columns="prior_gp"), n_boot=300).gaps[0]
    assert abs(overall.raw_diff - plain.diff) < 1e-9  # same number, without the adjustment
    assert overall.raw_ci_low < overall.raw_diff < overall.raw_ci_high


def test_sixty_day_outcome_and_rep_check() -> None:
    df = synthetic(effect=20.0)
    df["gp_60d"] = df["gp"] * 1.5
    df["rep_id"] = ["R1" if int(m[1:]) % 3 else "R2" for m in df["merchant_id"]]
    sixty = readout(df, n_boot=200, outcome="gp_60d")
    thirty = readout(df, n_boot=200)
    assert sixty.outcome == "gp_60d"
    assert sixty.gaps[0].gp_call > thirty.gaps[0].gp_call
    assert [r for r, _, _ in sixty.top_reps_hold] == ["R1", "R2"]
    assert readout(df.drop(columns="rep_id"), n_boot=50).top_reps_hold == []


def guard_rows(merchants: list[str], n: int, restocked: int, days: int) -> list[dict[str, Any]]:
    rows = []
    for m in merchants:
        for i in range(n):
            rows.append(
                {
                    "merchant_id": m,
                    "sold_out_date": "2027-02-08",
                    "restocked_date": f"2027-02-{8 + days:02d}" if i < restocked else None,
                    "schedule_active": False,
                }
            )
    return rows


HOLD = [m for m in MERCHANTS if held_out(m)][:60]
CALL = [m for m in MERCHANTS if not held_out(m)][:60]


def test_guard_passes_the_expected_speed_gap() -> None:
    # Held-out deals restock later, not less: 14 days 40% vs 30%, 30 days 50% vs 50%.
    df = pd.DataFrame(
        guard_rows(CALL, 5, 4, 10)
        + guard_rows(CALL, 5, 1, 20)
        + guard_rows(HOLD, 5, 3, 10)
        + guard_rows(HOLD, 5, 2, 20)
    )
    result = guard(df, "2027-03-29")
    assert not result.stop and result.lines[0].n_hold == 600


def test_guard_trips_when_held_out_merchants_are_left_stuck() -> None:
    df = pd.DataFrame(guard_rows(CALL, 10, 5, 20) + guard_rows(HOLD, 10, 3, 20))
    result = guard(df, "2027-03-29")  # 30 days: 50% against 30%
    assert result.stop and "30 days" in result.why
    assert not result.lines[0].trips  # nothing restocked inside 14 days in either group


def test_guard_waits_for_enough_sold_outs() -> None:
    df = pd.DataFrame(guard_rows(CALL[:5], 10, 9, 5) + guard_rows(HOLD[:5], 10, 0, 5))
    assert not guard(df, "2027-03-29").stop  # 50 each: too few to judge
