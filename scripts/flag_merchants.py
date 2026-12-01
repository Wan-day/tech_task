"""Flag merchants from their free text with the LLM (each flag backed by a quote).

    uv run --env-file .env python scripts/flag_merchants.py [--rep R10] [--merchant M10008 ...]
        [--all] [--limit N] [--data data-pack/data] [--out cache/flags.json]

--all checks every merchant in the data folder. With no network (or no key) each merchant
comes back "not checked" with the reason, and the script still writes its output.

Spends LLM budget on merchants not yet in the cache; prints the calls made and the total
spend. Output holds quotes from the raw text, so it goes to cache/ (not committed).
"""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from desk.config import load_settings
from desk.data import DataError, load_csv
from desk.flags import detect
from desk.llm import Gateway
from desk.texts import load_texts


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rep", action="append", default=[])
    parser.add_argument("--merchant", action="append", default=[])
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--data", type=Path, default=Path("data-pack/data"))
    parser.add_argument("--out", type=Path, default=Path("cache/flags.json"))
    args = parser.parse_args()

    merchants = load_csv(args.data, "merchants.csv")
    if isinstance(merchants, DataError):
        print(f"error: {merchants.message}", file=sys.stderr)
        return 1
    chosen = merchants[
        args.all | merchants["rep_id"].isin(args.rep) | merchants["merchant_id"].isin(args.merchant)
    ]
    # Named merchants first, so a --limit sample always includes them.
    chosen = chosen.assign(named=~chosen["merchant_id"].isin(args.merchant)).sort_values(
        ["named", "merchant_id"]
    )
    if args.limit:
        chosen = chosen.head(args.limit)
    texts = load_texts(args.data, set(chosen["merchant_id"]))
    if isinstance(texts, DataError):
        print(f"error: {texts.message}", file=sys.stderr)
        return 1

    gateway = Gateway(load_settings(), Path("cache/llm"))
    results = [
        detect(str(mid), str(name), texts[str(mid)], gateway)
        for mid, name in zip(chosen["merchant_id"], chosen["merchant_name"], strict=True)
    ]
    previous = json.loads(args.out.read_text()) if args.out.exists() else {}
    previous.update({r.merchant_id: asdict(r) for r in results})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(previous, indent=1, ensure_ascii=False))

    not_checked = [r for r in results if not r.checked]
    flagged = [r for r in results if r.flags]
    print(
        f"{len(results)} merchants: {len(flagged)} flagged,"
        f" {sum(len(r.flags) for r in results)} flags,"
        f" {sum(r.dropped for r in results)} dropped by validation,"
        f" {len(not_checked)} not checked"
    )
    for r in not_checked[:5]:
        print(f"  not checked {r.merchant_id}: {r.message}")
    print(
        f"LLM: {gateway.calls} paid calls, {gateway.cache_hits} from cache,"
        f" total spend so far USD {gateway.spent():.4f}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
