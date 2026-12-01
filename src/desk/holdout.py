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
END = "2027-03-17"  # six weeks of sold-outs; first readout 21 April 2027 (30-day GP)
# 60-day GP is the fixed secondary outcome (Priya, 1 Dec): named before the start so it
# isn't chosen after seeing the answer. Readout 19 May 2027 (30 June with the second stage).
GP_60D_WINDOW_DAYS = 60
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
    gp_call: float  # mean GP per sold-out, £ (unadjusted)
    gp_hold: float
    diff: float  # call minus holdout, adjusted for prior GP: the main number
    ci_low: float  # 95% interval, bootstrap over merchants
    ci_high: float
    raw_diff: float  # unadjusted, shown next to it so nobody can say it was massaged
    raw_ci_low: float
    raw_ci_high: float


@dataclass(frozen=True)
class Readout:
    outcome: str  # "gp" (30 days, main) or "gp_60d" (fixed secondary)
    gaps: list[ArmGap]  # "all" first, then bands
    connected_call: float  # share of call-arm sold-outs with a connected call
    connected_hold: float  # should be near 0; callbacks and reps calling anyway
    per_connected_call: float | None  # diff / (connected_call - connected_hold)
    per_connected_ci: tuple[float, float] | None
    restocked_call: float
    restocked_hold: float
    # Sanity check, not a test: the reps with the biggest share of held-out sold-outs,
    # as (rep_id, share of holdout, share of call arm). Empty without a rep_id column.
    top_reps_hold: list[tuple[str, float, float]]


def readout(
    sold_outs: pd.DataFrame,
    start: str = START,
    end: str = END,
    salt: str = SALT,
    share: Decimal = SHARE,
    n_boot: int = 2000,
    seed: int = 0,
    outcome: str = "gp",
) -> Readout:
    """sold_outs needs: merchant_id, size_band, sold_out_date, schedule_active, connected,
    restocked, and the outcome column: gp (£, 30 days after; the main readout) or gp_60d
    (the fixed secondary). Only sold-outs whose window is complete belong in it.

    With a prior_gp column (the merchant's mean GP per sold-out before the holdout began),
    the gap is adjusted for it: same expected answer, about a quarter narrower interval,
    because most of the spread in GP is which merchant it is. The unadjusted gap is always
    reported next to it."""
    df = sold_outs[
        (sold_outs["sold_out_date"] >= start)
        & (sold_outs["sold_out_date"] <= end)
        & ~sold_outs["schedule_active"]
    ].copy()
    df["hold"] = [held_out(m, salt, share) for m in df["merchant_id"]]
    df["raw"] = df[outcome].astype(float)
    df["y"] = df["raw"]
    if "prior_gp" in df and len(df) > 1 and df["prior_gp"].var() > 0:
        theta = df["raw"].cov(df["prior_gp"]) / df["prior_gp"].var()
        df["y"] = df["raw"] - theta * (df["prior_gp"] - df["prior_gp"].mean())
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
    top_reps: list[tuple[str, float, float]] = []
    if "rep_id" in df and len(hold) and len(call):
        in_hold = hold["rep_id"].value_counts(normalize=True)
        in_call = call["rep_id"].value_counts(normalize=True)
        top_reps = [
            (str(r), float(s), float(in_call.get(r, 0.0))) for r, s in in_hold.head(3).items()
        ]
    return Readout(
        outcome=outcome,
        gaps=gaps,
        connected_call=conn_call,
        connected_hold=conn_hold,
        per_connected_call=per_conn,
        per_connected_ci=per_ci,
        restocked_call=float(call["restocked"].mean()) if len(call) else 0.0,
        restocked_hold=float(hold["restocked"].mean()) if len(hold) else 0.0,
        top_reps_hold=top_reps,
    )


def _gap(label: str, df: pd.DataFrame, rng: np.random.Generator, n_boot: int) -> ArmGap:
    per_merchant = df.groupby(["hold", "merchant_id"])[["y", "raw"]].agg(["sum", "size"])
    arms: dict[bool, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
    for hold in (False, True):
        if hold in per_merchant.index.get_level_values(0):
            part = per_merchant.loc[hold]
            arms[hold] = (
                part[("y", "sum")].to_numpy(float),
                part[("raw", "sum")].to_numpy(float),
                part[("y", "size")].to_numpy(float),
            )
        else:
            arms[hold] = (np.zeros(0), np.zeros(0), np.zeros(0))

    def mean(sums: np.ndarray, sizes: np.ndarray) -> float:
        return float(sums.sum() / sizes.sum()) if sizes.sum() else float("nan")

    diff = mean(arms[False][0], arms[False][2]) - mean(arms[True][0], arms[True][2])
    raw_diff = mean(arms[False][1], arms[False][2]) - mean(arms[True][1], arms[True][2])
    boots, raw_boots = [], []
    for _ in range(n_boot):
        adjusted, plain = [], []
        for hold in (False, True):
            ys, raws, sizes = arms[hold]
            pick = rng.integers(0, len(ys), len(ys)) if len(ys) else np.zeros(0, int)
            adjusted.append(mean(ys[pick], sizes[pick]))
            plain.append(mean(raws[pick], sizes[pick]))
        boots.append(adjusted[0] - adjusted[1])
        raw_boots.append(plain[0] - plain[1])
    low, high = np.nanpercentile(boots, [2.5, 97.5])
    raw_low, raw_high = np.nanpercentile(raw_boots, [2.5, 97.5])
    return ArmGap(
        label=label,
        n_call=int(arms[False][2].sum()),
        n_hold=int(arms[True][2].sum()),
        gp_call=mean(arms[False][1], arms[False][2]),
        gp_hold=mean(arms[True][1], arms[True][2]),
        diff=diff,
        ci_low=float(low),
        ci_high=float(high),
        raw_diff=raw_diff,
        raw_ci_low=float(raw_low),
        raw_ci_high=float(raw_high),
    )


# Merchant protection (Greg, 1 Dec: "these ones have nothing topping them up"). Checked every
# Monday while the holdout runs. Calls speed restocks up, so held-out deals are expected to
# trail by about 7 points at 14 days and 1-2 points at 30 days (past data: called 39% vs
# left alone 19% at 14 days, 54% vs 50% at 30, with about a third of sold-outs connected).
# The lines sit above that, so they catch merchants left stuck, not the effect we measure.
GUARD_14_GAP = 0.15
GUARD_30_GAP = 0.08
GUARD_MIN_N = 100  # sold-outs counted in each arm before a gap rule can trip


@dataclass(frozen=True)
class GuardLine:
    days: int
    n_call: int
    n_hold: int
    restocked_call: float
    restocked_hold: float
    trips: bool


@dataclass(frozen=True)
class Guard:
    lines: list[GuardLine]  # 14 and 30 days
    stop: bool
    why: str


def guard(
    sold_outs: pd.DataFrame,
    as_of: str,
    start: str = START,
    end: str = END,
    salt: str = SALT,
    share: Decimal = SHARE,
) -> Guard:
    """sold_outs: merchant_id, sold_out_date, restocked_date (blank if not), schedule_active."""
    df = sold_outs[
        (sold_outs["sold_out_date"] >= start)
        & (sold_outs["sold_out_date"] <= end)
        & ~sold_outs["schedule_active"]
    ].copy()
    df["hold"] = [held_out(m, salt, share) for m in df["merchant_id"]]
    gone = pd.to_datetime(df["restocked_date"]) - pd.to_datetime(df["sold_out_date"])
    lines, reasons = [], []
    for days, gap in ((14, GUARD_14_GAP), (30, GUARD_30_GAP)):
        cutoff = (pd.Timestamp(as_of) - pd.Timedelta(days=days)).strftime("%Y-%m-%d")
        old = df["sold_out_date"] <= cutoff
        done = gone.dt.days.le(days)
        call, hold = old & ~df["hold"], old & df["hold"]
        r_call = float(done[call].mean()) if call.any() else float("nan")
        r_hold = float(done[hold].mean()) if hold.any() else float("nan")
        enough = int(call.sum()) >= GUARD_MIN_N and int(hold.sum()) >= GUARD_MIN_N
        trips = enough and r_hold < r_call - gap
        if trips:
            reasons.append(
                f"held-out deals restocked within {days} days {r_hold:.0%} against"
                f" {r_call:.0%}, more than {gap:.0%} behind"
            )
        lines.append(GuardLine(days, int(call.sum()), int(hold.sum()), r_call, r_hold, trips))
    why = "; ".join(reasons) if reasons else "within the rule"
    return Guard(lines=lines, stop=bool(reasons), why=why)
