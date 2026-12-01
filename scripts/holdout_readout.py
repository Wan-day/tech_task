"""Read out the restock-call holdout: what a restock task (and a connected call) is worth.

    uv run python scripts/holdout_readout.py [--start 2027-02-04] [--end 2027-03-17]
        [--as-of YYYY-MM-DD] [--salt ...] [--data data-pack/data]

Only sold-outs whose 30-day GP window has closed by --as-of are counted. Run on past data
with a made-up split (any dates before the holdout, e.g. --start 2026-06-01 --end
2026-07-12) it should report a gap near £0: both arms were treated the same then.
"""

import argparse
import sys
from pathlib import Path

import pandas as pd

from desk.data import DataError, classify_sold_outs, clean_activities, load_csv, schedule_active
from desk.holdout import END, GP_WINDOW_DAYS, SALT, START, readout


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default=START)
    parser.add_argument("--end", default=END)
    parser.add_argument("--as-of")
    parser.add_argument("--salt", default=SALT)
    parser.add_argument("--data", type=Path, default=Path("data-pack/data"))
    args = parser.parse_args()

    loaded = [
        load_csv(args.data, "sold_out_deals.csv", money=("gp_30d_after_gbp",)),
        load_csv(args.data, "activities.csv"),
        load_csv(args.data, "auto_replenish_schedules.csv"),
        load_csv(args.data, "merchants.csv"),
    ]
    for df in loaded:
        if isinstance(df, DataError):
            print(f"error: {df.message}", file=sys.stderr)
            return 1
    sold_outs, activities, schedules, merchants = loaded
    assert isinstance(sold_outs, pd.DataFrame) and isinstance(activities, pd.DataFrame)
    assert isinstance(schedules, pd.DataFrame) and isinstance(merchants, pd.DataFrame)

    as_of = args.as_of or str(sold_outs["sold_out_date"].max())
    closed = (pd.Timestamp(as_of) - pd.Timedelta(days=GP_WINDOW_DAYS)).strftime("%Y-%m-%d")
    end = min(args.end, closed)
    if end < args.start:
        print(f"no sold-out between {args.start} and {args.end} has 30 days of GP by {as_of}")
        return 1
    groups = classify_sold_outs(sold_outs, clean_activities(activities))
    frame = sold_outs.assign(
        schedule_active=schedule_active(sold_outs, schedules).to_numpy(),
        connected=(groups == "called").to_numpy(),
        restocked=sold_outs["restocked_date"].notna().to_numpy(),
        gp=sold_outs["gp_30d_after_pence"].astype(float).to_numpy() / 100,
    ).merge(merchants[["merchant_id", "size_band"]], on="merchant_id")
    # Each merchant's mean GP per sold-out in the 180 days before the start; band mean if none.
    before = (pd.Timestamp(args.start) - pd.Timedelta(days=180)).strftime("%Y-%m-%d")
    prior = frame[(frame["sold_out_date"] >= before) & (frame["sold_out_date"] < args.start)]
    frame["prior_gp"] = frame["merchant_id"].map(prior.groupby("merchant_id")["gp"].mean())
    frame["prior_gp"] = frame["prior_gp"].fillna(frame.groupby("size_band")["gp"].transform("mean"))
    result = readout(frame, args.start, end, args.salt)

    print(f"Sold-outs {args.start} to {end} (30-day GP complete by {as_of}), no schedule.")
    print(
        "Restock task worth (call arm minus holdout, 30-day GP per sold-out, adjusted for"
        " prior GP, 95% interval):"
    )
    for g in result.gaps:
        print(
            f"  {g.label:>3}: £{g.diff:6.2f}  [£{g.ci_low:.2f} to £{g.ci_high:.2f}]"
            f"  call £{g.gp_call:.2f} (n={g.n_call})  holdout £{g.gp_hold:.2f} (n={g.n_hold})"
        )
    print(
        f"Connected call: {result.connected_call:.0%} of call arm,"
        f" {result.connected_hold:.0%} of holdout."
        f" Restocked: {result.restocked_call:.0%} vs {result.restocked_hold:.0%}."
    )
    if result.per_connected_call is not None and result.per_connected_ci is not None:
        low, high = result.per_connected_ci
        print(f"Per connected call: £{result.per_connected_call:.2f} [£{low:.2f} to £{high:.2f}]")
    else:
        print("Per connected call: not estimable (call rates in the two arms are too close).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
