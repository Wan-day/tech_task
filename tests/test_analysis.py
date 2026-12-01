import pandas as pd
import pytest

from desk.analysis import call_effect


def rows(band: str, group: str, *gp: int | None) -> list[dict[str, object]]:
    return [{"size_band": band, "group": group, "gp_30d_after_pence": g} for g in gp]


def test_weights_by_calls_and_by_sold_outs() -> None:
    df = pd.DataFrame(
        rows("A", "called", 300, 500)  # mean 400
        + rows("A", "left_alone", 100, 100)  # mean 100 -> diff 300
        + rows("B", "called", 200)  # mean 200
        + rows("B", "left_alone", 100, 100, 100, 100, 100)  # mean 100 -> diff 100
    )
    effect = call_effect(df, ["size_band"])
    assert list(effect.by_stratum["diff"]) == [300, 100]
    # calls: A=2, B=1 -> (600 + 100) / 3
    assert effect.weighted_by_calls == pytest.approx(700 / 3)
    # sold-outs: A=4, B=6 -> (1200 + 600) / 10
    assert effect.weighted_by_sold_outs == pytest.approx(180)


def test_ignores_attempted_missing_outcomes_and_one_sided_strata() -> None:
    df = pd.DataFrame(
        rows("A", "called", 200, None)
        + rows("A", "left_alone", 100)
        + rows("A", "attempted", 10_000)
        + rows("C", "called", 999)  # no left-alone in C
    )
    effect = call_effect(df, ["size_band"])
    assert list(effect.by_stratum.index) == ["A"]
    assert effect.weighted_by_calls == pytest.approx(100)
