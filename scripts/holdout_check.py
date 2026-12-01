"""Weekly merchant-protection check for the restock holdout. Run on Mondays from 22 Feb 2027;
paste the output to Greg and Hana.

    uv run --env-file .env python scripts/holdout_check.py [AS_OF] [--data data-pack/data]

Reads sold-outs since the holdout start from the sandbox (GET only); schedules from the data
pack. Exit code 3 means a line tripped: ask Hana's team to remove the desk:holdout rows from
suppressions.csv. Held-out merchants then get tasks again from the next morning.
"""

import argparse
import sys
from datetime import date
from pathlib import Path

import pandas as pd

from desk.config import load_settings
from desk.data import DataError, load_csv, schedule_active
from desk.holdout import END, GUARD_14_GAP, GUARD_30_GAP, GUARD_MIN_N, START, guard
from desk.sandbox import SandboxError, fetch_all, make_client


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("as_of", nargs="?", default=date.today().isoformat())
    parser.add_argument("--data", type=Path, default=Path("data-pack/data"))
    args = parser.parse_args()

    schedules = load_csv(args.data, "auto_replenish_schedules.csv")
    if isinstance(schedules, DataError):
        print(f"error: {schedules.message}", file=sys.stderr)
        return 1
    client = make_client(load_settings())
    if isinstance(client, SandboxError):
        print(f"error: {client.message}", file=sys.stderr)
        return 1
    with client:
        rows = fetch_all(client, "/soldouts", {"from": START, "to": min(args.as_of, END)})
    if isinstance(rows, SandboxError):
        print(f"error: {rows.message}", file=sys.stderr)
        return 1
    cols = ["sold_out_id", "deal_id", "merchant_id", "sold_out_date", "restocked_date"]
    sold_outs = pd.DataFrame(rows, columns=cols)
    sold_outs["schedule_active"] = schedule_active(sold_outs, schedules).to_numpy()

    result = guard(sold_outs, args.as_of)
    print(f"Restock holdout check, {args.as_of} (sold-outs {START} to {END}, no schedule)")
    for line in result.lines:
        print(
            f"- Restocked within {line.days} days: held out {_pct(line.restocked_hold)}"
            f" (n={line.n_hold}), call group {_pct(line.restocked_call)} (n={line.n_call})"
        )
    print(
        f"- Rule: stop if held out trails by more than {GUARD_14_GAP:.0%} at 14 days or"
        f" {GUARD_30_GAP:.0%} at 30 days, once each group has {GUARD_MIN_N}+"
    )
    if result.stop:
        print(f"STOP: {result.why}. Hana's team, please remove the desk:holdout rows.")
        return 3
    print(f"OK: {result.why}.")
    return 0


def _pct(share: float) -> str:
    return "n/a" if share != share else f"{share:.0%}"


if __name__ == "__main__":
    sys.exit(main())
