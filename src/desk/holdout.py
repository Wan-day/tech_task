"""The restock-call holdout: who is held out, and the readout of what calls are worth.

Unit: the merchant. A fixed hash of the merchant id puts 30% of merchants in the holdout,
so assignment is random but anyone can recompute it. Held-out merchants get no restock task
(routing's suppression list, merchant-only rows) and the rep page says "Holdout: don't call".
Promised callbacks are still called; routing never suppresses them.

The readout compares everyone assigned to each arm, whether or not a call actually happened
(intention to treat), so reps calling anyway can't bias it. Sold-outs on a running
auto-replenish schedule are left out: they get no task in either arm.
"""

import hashlib
from dataclasses import dataclass
from decimal import Decimal

import numpy as np
import pandas as pd

SALT = "desk-restock-holdout-2027"
SHARE = Decimal("0.30")
START = "2027-02-04"  # first sold-out day after the change review on Wednesday 3 February
END = "2027-03-17"  # six weeks of sold-outs; first readout 21 April 2027
# Planned second stage, only if the first readout's interval for a connected call still
# includes break-even (see docs/holdout-design.md); final readout 2 June 2027.
EXTENDED_END = "2027-04-28"
GP_WINDOW_DAYS = 30
SOURCE = "desk:holdout"


def held_out(merchant_id: str, salt: str = SALT, share: Decimal = SHARE) -> bool:
    digest = hashlib.sha256(f"{salt}:{merchant_id}".encode()).digest()
    position = Decimal(int.from_bytes(digest[:8], "big")) / Decimal(2**64)
    return position < share


def in_window(date: str, start: str = START, end: str = END) -> bool:
    return start <= date <= end


def suppression_rows(
    merchants: pd.DataFrame, salt: str = SALT, share: Decimal = SHARE
) -> pd.DataFrame:
    """Merchant-only rows for routing's suppressions.csv. Do-not-contact merchants get no task
    anyway, so they are left off."""
    eligible = merchants[merchants["do_not_contact"] != "1"]
    chosen = sorted(m for m in eligible["merchant_id"] if held_out(m, salt, share))
    return pd.DataFrame(
        {
            "deal_id": "",
            "merchant_id": chosen,
            "reason": f"restock holdout {START} to {END} ({share:.0%} of merchants)",
            "source": SOURCE,
            "added_on": START,
        },
        columns=["deal_id", "merchant_id", "reason", "source", "added_on"],
    )


@dataclass(frozen=True)
class ArmGap:
    label: str  # "all" or a size band
    n_call: int  # sold-outs in the call arm
    n_hold: int
    gp_call: float  # mean 30-day GP per sold-out, £ (unadjusted)
    gp_hold: float
    diff: float  # call minus holdout, adjusted for prior GP: what a restock task is worth
    ci_low: float  # 95% interval, bootstrap over merchants
    ci_high: float


@dataclass(frozen=True)
class Readout:
    gaps: list[ArmGap]  # "all" first, then bands
    connected_call: float  # share of call-arm sold-outs with a connected call
    connected_hold: float  # should be near 0; callbacks and reps calling anyway
    per_connected_call: float | None  # diff / (connected_call - connected_hold)
    per_connected_ci: tuple[float, float] | None
    restocked_call: float
    restocked_hold: float


def readout(
    sold_outs: pd.DataFrame,
    start: str = START,
    end: str = END,
    salt: str = SALT,
    share: Decimal = SHARE,
    n_boot: int = 2000,
    seed: int = 0,
) -> Readout:
    """sold_outs needs: merchant_id, size_band, sold_out_date, schedule_active, connected,
    restocked, gp (£, 30 days after). Only sold-outs whose 30 days are complete belong in it.

    With a prior_gp column (the merchant's mean GP per sold-out before the holdout began),
    the gap is adjusted for it: same expected answer, about a quarter narrower interval,
    because most of the spread in GP is which merchant it is."""
    df = sold_outs[
        (sold_outs["sold_out_date"] >= start)
        & (sold_outs["sold_out_date"] <= end)
        & ~sold_outs["schedule_active"]
    ].copy()
    df["hold"] = [held_out(m, salt, share) for m in df["merchant_id"]]
    df["y"] = df["gp"]
    if "prior_gp" in df and len(df) > 1 and df["prior_gp"].var() > 0:
        theta = df["gp"].cov(df["prior_gp"]) / df["prior_gp"].var()
        df["y"] = df["gp"] - theta * (df["prior_gp"] - df["prior_gp"].mean())
    rng = np.random.default_rng(seed)

    gaps = [_gap("all", df, rng, n_boot)]
    gaps += [_gap(str(b), g, rng, n_boot) for b, g in sorted(df.groupby("size_band"))]

    call, hold = df[~df["hold"]], df[df["hold"]]
    conn_call = float(call["connected"].mean()) if len(call) else 0.0
    conn_hold = float(hold["connected"].mean()) if len(hold) else 0.0
    uptake = conn_call - conn_hold
    per_conn = per_ci = None
    if uptake > 0.05:  # too little difference in calls and the ratio means nothing
        per_conn = gaps[0].diff / uptake
        per_ci = (gaps[0].ci_low / uptake, gaps[0].ci_high / uptake)
    return Readout(
        gaps=gaps,
        connected_call=conn_call,
        connected_hold=conn_hold,
        per_connected_call=per_conn,
        per_connected_ci=per_ci,
        restocked_call=float(call["restocked"].mean()) if len(call) else 0.0,
        restocked_hold=float(hold["restocked"].mean()) if len(hold) else 0.0,
    )


def _gap(label: str, df: pd.DataFrame, rng: np.random.Generator, n_boot: int) -> ArmGap:
    per_merchant = df.groupby(["hold", "merchant_id"])["y"].agg(["sum", "size"])
    arms = {}
    for hold in (False, True):
        part = per_merchant.loc[hold] if hold in per_merchant.index.get_level_values(0) else None
        arms[hold] = (
            (part["sum"].to_numpy(float), part["size"].to_numpy(float))
            if part is not None
            else (np.zeros(0), np.zeros(0))
        )

    def mean(sums: np.ndarray, sizes: np.ndarray) -> float:
        return float(sums.sum() / sizes.sum()) if sizes.sum() else float("nan")

    diff = mean(*arms[False]) - mean(*arms[True])
    gp_call = float(df.loc[~df["hold"], "gp"].mean()) if (~df["hold"]).any() else float("nan")
    gp_hold = float(df.loc[df["hold"], "gp"].mean()) if df["hold"].any() else float("nan")
    boots = []
    for _ in range(n_boot):
        means = []
        for hold in (False, True):
            sums, sizes = arms[hold]
            pick = rng.integers(0, len(sums), len(sums)) if len(sums) else np.zeros(0, int)
            means.append(mean(sums[pick], sizes[pick]))
        boots.append(means[0] - means[1])
    low, high = np.nanpercentile(boots, [2.5, 97.5]) if boots else (float("nan"),) * 2
    return ArmGap(
        label=label,
        n_call=int(arms[False][1].sum()),
        n_hold=int(arms[True][1].sum()),
        gp_call=gp_call,
        gp_hold=gp_hold,
        diff=diff,
        ci_low=float(low),
        ci_high=float(high),
    )
