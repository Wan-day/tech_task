"""Write the routing sold-out suppression list from the auto-replenish schedules.

    uv run python scripts/build_suppressions.py AS_OF [data-pack/data] [results/suppressions.csv]

AS_OF is the date the list is built for (YYYY-MM-DD). Deals of kept-back merchants are
written to <out>_kept_back.csv instead, for the weekly stop check. Reads the data pack
only. The output goes to Merchant Ops with the change request; it is not routing's shipped
file.
"""

import sys
from pathlib import Path

from desk.data import DataError, load_csv
from desk.suppression import FREEZE_END, KEEP_BACK_SHARE, build_suppression_list, kept_back


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    as_of = sys.argv[1]
    data_dir = Path(sys.argv[2] if len(sys.argv) > 2 else "data-pack/data")
    target = Path(sys.argv[3] if len(sys.argv) > 3 else "results/suppressions.csv")
    schedules = load_csv(data_dir, "auto_replenish_schedules.csv")
    if isinstance(schedules, DataError):
        print(f"error: {schedules.message}", file=sys.stderr)
        return 1
    keep_back = frozenset(m for m in schedules["merchant_id"] if kept_back(m))
    result = build_suppression_list(schedules, as_of, keep_back=keep_back)
    everything = build_suppression_list(schedules, as_of).rows
    kept = everything[~everything["deal_id"].isin(result.rows["deal_id"])]
    target.parent.mkdir(parents=True, exist_ok=True)
    result.rows.to_csv(target, index=False)
    kept_target = target.with_name(target.stem + "_kept_back.csv")
    kept[["deal_id", "merchant_id"]].to_csv(kept_target, index=False)
    print(
        f"wrote {target}: {len(result.rows)} deals"
        f" ({result.rows['merchant_id'].nunique()} merchants)."
        f" {result.running} deals have a schedule running on {as_of};"
        f" {result.ending_in_freeze} left out because it ends by {FREEZE_END};"
        f" {result.kept_back} kept back ({KEEP_BACK_SHARE:.0%} of merchants) in {kept_target}."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
