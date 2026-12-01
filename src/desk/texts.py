"""Free text per merchant: rep notes, replies to Deal Alert emails, reviews and refund reasons.

Cleaned before anything reads it:
- CRM sync-replay duplicates (same merchant, time and text, new id) are dropped.
- Text that was UTF-8 read as Windows-1252 ("Weâ€™re", "Â£") is repaired.
Notes are cut off at 500 characters in the export; that can't be undone, only noted.
"""

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from desk.data import DataError, load_csv

# file, id column, date column, text column, source label
SOURCES = [
    ("rep_notes.csv", "note_id", "created_at", "text", "rep_note"),
    ("deal_alert_replies.csv", "reply_id", "received_at", "text", "alert_reply"),
    ("reviews.csv", "review_id", "created_at", "text", "review"),
    ("refunds.csv", "refund_id", "created_at", "reason_text", "refund_reason"),
]
NOTE_CUT_OFF = 500

_MOJIBAKE_MARKERS = ("â€", "Â", "Ã")


@dataclass(frozen=True)
class TextItem:
    item_id: str
    source: str
    date: str  # YYYY-MM-DD
    text: str


def fix_mojibake(text: str) -> str:
    """Repair UTF-8 text that was read as Windows-1252, e.g. 'Â£5' -> '£5'. Else unchanged."""
    if not any(marker in text for marker in _MOJIBAKE_MARKERS):
        return text
    try:
        return text.encode("cp1252").decode("utf-8")
    except UnicodeEncodeError, UnicodeDecodeError:
        return text


def load_texts(data_dir: Path, merchant_ids: set[str]) -> dict[str, list[TextItem]] | DataError:
    """Every text item for the given merchants, oldest first."""
    items: dict[str, list[TextItem]] = {m: [] for m in merchant_ids}
    for name, id_col, date_col, text_col, source in SOURCES:
        df = load_csv(data_dir, name)
        if isinstance(df, DataError):
            return df
        missing = {id_col, date_col, text_col, "merchant_id"} - set(df.columns)
        if missing:
            return DataError(f"{name}: missing columns {sorted(missing)}")
        df = df[df["merchant_id"].isin(merchant_ids) & df[text_col].notna()]
        key = [c for c in df.columns if c != id_col]
        df = df.drop_duplicates(subset=key)
        for merchant_id, item_id, date, text in zip(
            df["merchant_id"], df[id_col], df[date_col], df[text_col], strict=True
        ):
            items[str(merchant_id)].append(
                TextItem(
                    item_id=str(item_id),
                    source=source,
                    date=str(date)[:10],
                    text=fix_mojibake(str(text)).strip(),
                )
            )
    for merchant_items in items.values():
        merchant_items.sort(key=lambda i: (i.date, i.item_id))
    return items


def as_frame(items: list[TextItem]) -> pd.DataFrame:
    return pd.DataFrame([i.__dict__ for i in items], columns=["item_id", "source", "date", "text"])
