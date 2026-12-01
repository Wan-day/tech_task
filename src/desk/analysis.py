"""Compare called and left-alone sold-outs, within strata, the way the memo did.

Inputs are pence; effects come back in pence as floats (they are averages, not amounts).
"""

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class CallEffect:
    by_stratum: pd.DataFrame  # columns: n_called, n_left_alone, gp_called, gp_left_alone, diff
    weighted_by_calls: float  # the memo's weighting
    weighted_by_sold_outs: float  # what an average sold-out is worth calling


def call_effect(
    sold_outs: pd.DataFrame,
    strata: list[str],
    outcome: str = "gp_30d_after_pence",
) -> CallEffect:
    """Mean outcome of called minus left-alone, per stratum, then weighted two ways.

    Needs a `group` column (called / attempted / left_alone). Attempted rows and rows with
    no outcome are ignored. Strata missing either group are dropped.
    """
    rows = sold_outs[sold_outs["group"].isin(["called", "left_alone"])].dropna(subset=[outcome])
    rows = rows.assign(_outcome=rows[outcome].astype(float))
    stats = rows.groupby([*strata, "group"])["_outcome"].agg(["size", "mean"]).unstack("group")
    stats = stats.dropna()
    table = pd.DataFrame(
        {
            "n_called": stats[("size", "called")].astype(int),
            "n_left_alone": stats[("size", "left_alone")].astype(int),
            "gp_called": stats[("mean", "called")],
            "gp_left_alone": stats[("mean", "left_alone")],
        }
    )
    table["diff"] = table["gp_called"] - table["gp_left_alone"]
    calls = table["n_called"]
    both = table["n_called"] + table["n_left_alone"]
    return CallEffect(
        by_stratum=table,
        weighted_by_calls=float((table["diff"] * calls).sum() / calls.sum()),
        weighted_by_sold_outs=float((table["diff"] * both).sum() / both.sum()),
    )
