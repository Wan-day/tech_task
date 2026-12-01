"""Is the schedules export stale? Compare it with the sandbox and with the suppression list.

    uv run --env-file .env python scripts/compare_schedules.py AS_OF [data-pack/data]

Reads GROUPON_API_KEY from the environment. Makes GET calls only. Prints counts and the
deals the suppression list would gain or lose if it were built from the sandbox instead.
"""

import sys
from pathlib import Path

from desk.config import load_settings
from desk.data import DataError, load_csv
from desk.sandbox import SandboxError, fetch_all, make_client
from desk.schedules import compare, from_api
from desk.suppression import build_suppression_list


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    as_of = sys.argv[1]
    data_dir = Path(sys.argv[2] if len(sys.argv) > 2 else "data-pack/data")
    export = load_csv(data_dir, "auto_replenish_schedules.csv")
    if isinstance(export, DataError):
        print(f"error: {export.message}", file=sys.stderr)
        return 1
    client = make_client(load_settings())
    if isinstance(client, SandboxError):
        print(f"error: {client.message}", file=sys.stderr)
        return 1
    with client:
        rows = fetch_all(client, "/automation/schedules")
    if isinstance(rows, SandboxError):
        print(f"error: {rows.message}", file=sys.stderr)
        return 1
    live = from_api(rows)

    diff = compare(export, live)
    print(f"export:  {diff.export_rows} schedules, latest start {diff.export_latest_start}")
    print(f"sandbox: {diff.live_rows} schedules, latest start {diff.live_latest_start}")
    print(f"only in sandbox: {len(diff.only_live)}; only in export: {len(diff.only_export)};")
    print(f"end date differs: {len(diff.end_date_changed)}")

    from_export = set(build_suppression_list(export, as_of).rows["deal_id"])
    from_live = set(build_suppression_list(live, as_of).rows["deal_id"])
    print(
        f"suppression list on {as_of}: export {len(from_export)} deals,"
        f" sandbox {len(from_live)}; sandbox adds {len(from_live - from_export)},"
        f" drops {len(from_export - from_live)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
