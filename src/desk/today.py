"""One row per sold-out on today's list: what to do, why, and what the text says.

Today's sold-outs come live from the sandbox; everything else (merchants, schedules, call
history, text flags) is loaded once from the data pack and the flag cache. A rep's mark beats
the model: no_call and closed mean don't call, email_only means email.
"""

import json
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import pandas as pd

from desk.connect import connect_chances
from desk.data import DataError, clean_activities, load_csv, schedule_active
from desk.holdout import held_out, in_window
from desk.money import format_whole
from desk.restock import Action, RestockError, SoldOut, suggest

MARKS = {
    "no_call": "Don't call",
    "call_later": "Call later",
    "email_only": "Email only",
    "closed": "Closed",
}
LABELS = {
    Action.CALL: "Call",
    Action.CHECK_NOTES: "Check notes first",
    Action.EMAIL: "Email",
    Action.NOT_WORTH_A_CALL: "Don't bother",
    Action.SKIP_AUTOMATED: "Skip: automated",
    Action.HOLDOUT: "Holdout: don't call",
    Action.DO_NOT_CONTACT: "Don't call",
}
ORDER = list(LABELS)  # rows sort by this, then by £ for calls

# A "Call" turns into "Check notes first" when one of these flags is this recent. Older ones
# still show under the card; people change their minds (Renee, 1 Dec: Ivy Wakefield).
STOP_FLAGS = ("wont_restock", "prefers_email")
RECENT_FLAG_DAYS = 182


@dataclass(frozen=True)
class History:
    merchants: pd.DataFrame
    schedules: pd.DataFrame
    activities: pd.DataFrame  # cleaned
    reps: dict[str, str]  # rep_id -> name
    flags: dict[str, Any]  # merchant_id -> flag result from scripts/flag_merchants.py
    _chances: dict[str, dict[str, Decimal]] = field(default_factory=dict)

    def chances(self, as_of: str) -> dict[str, Decimal]:
        if as_of not in self._chances:
            self._chances[as_of] = connect_chances(self.activities, self.merchants, as_of)
        return self._chances[as_of]


@dataclass(frozen=True)
class Row:
    sold_out_id: str
    merchant_id: str
    merchant_name: str
    deal_name: str
    city: str
    size_band: str
    rep_id: str
    rep_name: str
    sold_out_time: str
    action: Action | None  # None when the suggestion failed
    label: str
    reason: str
    worth: str | None  # only for "call"
    flags: list[dict[str, str]]
    flags_checked: bool
    mark: dict[str, Any] | None
    net_pence: int = 0


def load_history(data_dir: Path, flags_path: Path) -> History | DataError:
    loaded = {
        name: load_csv(data_dir, f"{name}.csv")
        for name in ["merchants", "auto_replenish_schedules", "activities", "reps"]
    }
    for df in loaded.values():
        if isinstance(df, DataError):
            return df
    merchants, schedules, activities, reps = (
        loaded["merchants"],
        loaded["auto_replenish_schedules"],
        loaded["activities"],
        loaded["reps"],
    )
    assert not isinstance(merchants, DataError) and not isinstance(schedules, DataError)
    assert not isinstance(activities, DataError) and not isinstance(reps, DataError)
    try:
        flags = json.loads(flags_path.read_text()) if flags_path.exists() else {}
    except ValueError:
        flags = {}  # a broken cache means "not checked" everywhere, not a dead page
    return History(
        merchants=merchants,
        schedules=schedules,
        activities=clean_activities(activities),
        reps=dict(zip(reps["rep_id"], reps["rep_name"], strict=True)),
        flags=flags,
    )


def build_rows(
    sold_outs: list[dict[str, Any]], date: str, history: History, marks: dict[str, dict[str, Any]]
) -> list[Row]:
    if not sold_outs:
        return []
    frame = pd.DataFrame(
        {
            "sold_out_id": [str(s.get("sold_out_id", "")) for s in sold_outs],
            "deal_id": [str(s.get("deal_id", "")) for s in sold_outs],
            "sold_out_date": date,
        }
    )
    on_schedule = dict(
        zip(frame["sold_out_id"], schedule_active(frame, history.schedules), strict=True)
    )
    chances = history.chances(date)
    rows = [
        _row(s, date, bool(on_schedule[str(s.get("sold_out_id", ""))]), chances, history, marks)
        for s in sold_outs
    ]
    return sorted(
        rows,
        key=lambda r: (
            ORDER.index(r.action) if r.action else len(ORDER),
            -r.net_pence,
            r.sold_out_time,
        ),
    )


def _row(
    s: dict[str, Any],
    date: str,
    on_schedule: bool,
    chances: dict[str, Decimal],
    history: History,
    marks: dict[str, dict[str, Any]],
) -> Row:
    merchant_id = str(s.get("merchant_id", ""))
    band = str(s.get("size_band", ""))
    chance = chances.get(merchant_id)
    result = (
        suggest(
            SoldOut(
                sold_out_id=str(s.get("sold_out_id", "")),
                merchant_id=merchant_id,
                size_band=band,
                do_not_contact=bool(s.get("do_not_contact")),
                schedule_active=on_schedule,
                connect_chance=chance,
            )
        )
        if chance is not None
        else RestockError(str(s.get("sold_out_id", "")), f"no pick-up rate for band {band!r}")
    )
    mark = marks.get(merchant_id)
    flag_result = history.flags.get(merchant_id) or {}
    common: dict[str, Any] = {
        "sold_out_id": str(s.get("sold_out_id", "")),
        "merchant_id": merchant_id,
        "merchant_name": str(s.get("merchant_name", merchant_id)),
        "deal_name": str(s.get("deal_name", "")),
        "city": str(s.get("city", "")),
        "size_band": band,
        "rep_id": str(s.get("rep_id", "")),
        "rep_name": str(s.get("rep_name", "")),
        "sold_out_time": str(s.get("team_time", "")),
        "flags": list(flag_result.get("flags", [])),
        "flags_checked": bool(flag_result.get("checked")),
        "mark": mark,
    }
    if isinstance(result, RestockError):
        return Row(**common, action=None, label="No suggestion", reason=result.message, worth=None)

    action, reason = result.action, result.reason
    if (
        action not in (Action.DO_NOT_CONTACT, Action.SKIP_AUTOMATED)
        and in_window(date)
        and held_out(merchant_id)
    ):
        action = Action.HOLDOUT
        reason = (
            "This merchant is in the restock holdout: no restock call, so we can measure what"
            " calls are worth. A promised callback still goes ahead, and if they ask for a"
            " call, ring them."
        )
    if action is Action.CALL:
        since = (pd.Timestamp(date) - pd.Timedelta(days=RECENT_FLAG_DAYS)).strftime("%Y-%m-%d")
        recent = [
            f
            for f in common["flags"]
            if f.get("flag") in STOP_FLAGS and str(f.get("date", "")) >= since
        ]
        if recent:
            latest = max(recent, key=lambda f: str(f.get("date", "")))
            action = Action.CHECK_NOTES
            reason = (
                f'Worth a call on the numbers, but the notes say "{latest.get("quote", "")}"'
                f" ({str(latest.get('source', '')).replace('_', ' ')}, {latest.get('date', '')})."
                " Read them before ringing."
            )
    if mark and mark.get("mark") in ("no_call", "closed", "email_only"):
        action = Action.EMAIL if mark["mark"] == "email_only" else Action.DO_NOT_CONTACT
        reason = f"Marked {MARKS[mark['mark']].lower()} by {mark.get('marked_by', '?')}: " + str(
            mark.get("reason", "")
        )
    is_call = action is Action.CALL and result.expected_net is not None
    return Row(
        **common,
        action=action,
        label=LABELS[action],
        reason=reason,
        worth=format_whole(result.expected_net) if is_call and result.expected_net else None,
        net_pence=result.expected_net.pence if is_call and result.expected_net else 0,
    )
