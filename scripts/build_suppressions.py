"""Write the routing sold-out suppression list from the auto-replenish schedules.

    uv run python scripts/build_suppressions.py AS_OF [data-pack/data] [results/suppressions.csv]

AS_OF is the date the list is built for (YYYY-MM-DD). Reads the data pack only. The output
goes to Merchant Ops with the change request; it is not routing's shipped file.
"""

import sys
from pathlib import Path

from desk.data import DataError, load_csv
from desk.suppression import FREEZE_END, build_suppression_list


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
    result = build_suppression_list(schedules, as_of)
    target.parent.mkdir(parents=True, exist_ok=True)
    result.rows.to_csv(target, index=False)
    print(
        f"wrote {target}: {len(result.rows)} deals"
        f" ({result.rows['merchant_id'].nunique()} merchants)."
        f" {result.running} deals have a schedule running on {as_of};"
        f" {result.ending_in_freeze} left out because it ends by {FREEZE_END}."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
