"""Write the restock holdout's rows for routing's sold-out suppression list.

    uv run python scripts/build_holdout.py [data-pack/data] [results/holdout_suppressions.csv]

Merchant-only rows (source desk:holdout) for the 30% of merchants the hash puts in the
holdout. They are added to routing's suppressions.csv with the change that starts the
holdout, after the freeze; nothing here touches routing.
"""

import sys
from pathlib import Path

from desk.data import DataError, load_csv
from desk.holdout import END, SHARE, START, suppression_rows


def main() -> int:
    data_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "data-pack/data")
    target = Path(sys.argv[2] if len(sys.argv) > 2 else "results/holdout_suppressions.csv")
    merchants = load_csv(data_dir, "merchants.csv")
    if isinstance(merchants, DataError):
        print(f"error: {merchants.message}", file=sys.stderr)
        return 1
    rows = suppression_rows(merchants)
    target.parent.mkdir(parents=True, exist_ok=True)
    rows.to_csv(target, index=False)
    eligible = int((merchants["do_not_contact"] != "1").sum())
    print(
        f"wrote {target}: {len(rows)} of {eligible} contactable merchants held out"
        f" ({len(rows) / eligible:.1%}, target {SHARE:.0%}), {START} to {END}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
