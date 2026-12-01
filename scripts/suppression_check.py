"""Weekly stop check for the sold-out suppression. Run on Mondays; paste the output to Greg
and Hana.

    uv run --env-file .env python scripts/suppression_check.py SWITCHED_ON [AS_OF]
        [--list results/suppressions.csv]

Reads sold-outs since SWITCHED_ON from the sandbox (GET only) and compares deals on the list
with kept-back deals (<list>_kept_back.csv). Exit code 3 means the stop rule tripped: ask
Hana to set suppress_soldout_tasks to false in config/routing.json.
"""

import argparse
import sys
from datetime import date
from pathlib import Path

import pandas as pd

from desk.config import load_settings
from desk.restock import DEFAULT_MODEL
from desk.sandbox import SandboxError, fetch_all, make_client
from desk.suppression import CHECK_DAYS, MIN_COUNTED, STOP_FLOOR, STOP_GAP, stop_check


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("switched_on")
    parser.add_argument("as_of", nargs="?", default=date.today().isoformat())
    parser.add_argument("--list", type=Path, default=Path("results/suppressions.csv"))
    args = parser.parse_args()

    try:
        listed = set(pd.read_csv(args.list, dtype=str)["deal_id"])
        kept_path = args.list.with_name(args.list.stem + "_kept_back.csv")
        kept = set(pd.read_csv(kept_path, dtype=str)["deal_id"])
    except (OSError, KeyError, pd.errors.ParserError) as exc:
        print(f"error: can't read the lists ({exc})", file=sys.stderr)
        return 1
    client = make_client(load_settings())
    if isinstance(client, SandboxError):
        print(f"error: {client.message}", file=sys.stderr)
        return 1
    with client:
        rows = fetch_all(client, "/soldouts", {"from": args.switched_on, "to": args.as_of})
    if isinstance(rows, SandboxError):
        print(f"error: {rows.message}", file=sys.stderr)
        return 1
    sold_outs = pd.DataFrame(rows, columns=["deal_id", "sold_out_date", "restocked_date"])

    check = stop_check(sold_outs, listed, kept, args.switched_on, args.as_of)
    hours = check.tasks_saved * DEFAULT_MODEL.minutes_per_task / 60
    print(f"Sold-out suppression check, {args.as_of} (on since {args.switched_on})")
    print(f"- Tasks not created: {check.tasks_saved} (about {hours:.0f} rep hours)")
    print(
        f"- Restocked within {CHECK_DAYS} days, sold-outs {check.counted_from} to"
        f" {check.counted_to}: suppressed {_pct(check.suppressed_restocked)}"
        f" (n={check.suppressed}), kept back {_pct(check.kept_restocked)} (n={check.kept})"
    )
    print(
        f"- Rule: stop if suppressed is under {STOP_FLOOR:.0%}, or more than {STOP_GAP:.0%}"
        f" below kept back once both have {MIN_COUNTED}+"
    )
    if check.stop:
        print(f"STOP: {check.why}. Hana, please set suppress_soldout_tasks to false.")
        return 3
    print(f"OK: {check.why}.")
    return 0


def _pct(share: float) -> str:
    return "n/a" if share != share else f"{share:.0%}"  # NaN when nothing counted yet


if __name__ == "__main__":
    sys.exit(main())
