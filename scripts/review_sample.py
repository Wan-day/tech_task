"""Pick text flags for a rep to check: 3 per flag type, at random, from band A/B merchants.

    uv run python scripts/review_sample.py R10 [--include M10004] [--flags cache/flags.json]

Random (seeded) rather than hand-picked, so the rep's verdicts estimate how often flags are
right. Merchants named with --include always go in. Writes cache/review_<rep>.md.
"""

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from desk.data import DataError, load_csv
from desk.flags import FLAGS

PER_FLAG = 3
SEED = 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("rep")
    parser.add_argument("--include", action="append", default=[])
    parser.add_argument("--flags", type=Path, default=Path("cache/flags.json"))
    parser.add_argument("--data", type=Path, default=Path("data-pack/data"))
    args = parser.parse_args()

    merchants = load_csv(args.data, "merchants.csv")
    if isinstance(merchants, DataError):
        print(f"error: {merchants.message}", file=sys.stderr)
        return 1
    mine = merchants[merchants["rep_id"] == args.rep].set_index("merchant_id")
    results = json.loads(args.flags.read_text())
    rows = [
        {"merchant_id": mid, **flag}
        for mid, result in results.items()
        if mid in mine.index
        for flag in result["flags"]
    ]
    flags = pd.DataFrame(rows)
    flags["band"] = flags["merchant_id"].map(mine["size_band"])
    flags["name"] = flags["merchant_id"].map(mine["merchant_name"])

    picked = []
    for name in FLAGS:
        of_type = flags[flags["flag"] == name]
        forced = of_type[of_type["merchant_id"].isin(args.include)]
        pool = of_type[of_type["band"].isin(["A", "B"]) & ~of_type.index.isin(forced.index)]
        extra = pool.sample(n=min(PER_FLAG - len(forced), len(pool)), random_state=SEED)
        picked.append(pd.concat([forced, extra]))
    sample = pd.concat(picked)

    lines = [f"# Flags for {args.rep} to check ({len(sample)})", ""]
    for n, row in enumerate(sample.to_dict("records"), start=1):
        r = {k: str(v) for k, v in row.items()}
        lines += [
            f"{n}. **{r['name']}** ({r['merchant_id']}): {r['flag'].replace('_', ' ')}",
            f'   "{r["quote"]}" ({r["source"].replace("_", " ")}, {r["date"]})',
            f"   AI's reading: {r['why']}",
            "",
        ]
    target = Path(f"cache/review_{args.rep}.md")
    target.write_text("\n".join(lines))
    print(f"wrote {target}: {len(sample)} flags from {flags['merchant_id'].nunique()} merchants")
    return 0


if __name__ == "__main__":
    sys.exit(main())
