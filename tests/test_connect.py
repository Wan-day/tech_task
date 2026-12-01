from decimal import Decimal

import pandas as pd

from desk.connect import ConnectHistory, blended_chance, connect_chances, task_history


def act(
    merchant: str,
    task: str | None,
    date: str = "2026-06-01",
    type_: str = "call",
    duration: str | None = "300",
    subject: str = "Restock call - no change",
) -> dict[str, str | None]:
    return {
        "merchant_id": merchant,
        "sold_out_id": task,
        "activity_date": date,
        "type": type_,
        "duration_s": duration,
        "subject": subject,
    }


def voicemail(merchant: str, task: str) -> dict[str, str | None]:
    return act(merchant, task, type_="note", duration=None, subject="Left voicemail")


def test_no_history_gets_band_rate() -> None:
    assert blended_chance(ConnectHistory(0, 0), Decimal("0.8")) == Decimal("0.800")


def test_short_history_is_pulled_towards_band() -> None:
    # 0 of 2 tried: (0 + 5 x 0.8) / (2 + 5) = 0.571
    assert blended_chance(ConnectHistory(2, 0), Decimal("0.8")) == Decimal("0.571")


def test_long_history_mostly_speaks_for_itself() -> None:
    # 2 of 40: (2 + 4) / 45 = 0.133
    assert blended_chance(ConnectHistory(40, 2), Decimal("0.8")) == Decimal("0.133")


def test_task_history_counts_tasks_voicemails_and_window() -> None:
    acts = pd.DataFrame(
        [
            act("M1", "SO-1", duration="30", subject="No answer"),
            act("M1", "SO-1", duration="400"),  # second dial on the same task connects
            voicemail("M1", "SO-2"),  # failed attempt, logged as a note
            act("M1", "SO-3", type_="email", duration=None, subject="Your deal sold out"),
            act("M1", None),  # not a restock task
            act("M1", "SO-4", date="2025-05-01"),  # outside the 365-day window
            act("M1", "SO-5", date="2026-12-01"),  # on or after as_of
        ]
    )
    tasks = task_history(acts, as_of="2026-12-01")
    assert dict(zip(tasks["sold_out_id"], tasks["connected"], strict=True)) == {
        "SO-1": True,
        "SO-2": False,
    }


def test_connect_chances_per_merchant() -> None:
    acts = pd.DataFrame(
        [act("M1", f"SO-1{i}") for i in range(4)]  # M1: 4 of 4
        + [voicemail("M2", f"SO-2{i}") for i in range(4)]  # M2: 0 of 4
    )
    merchants = pd.DataFrame(
        [("M1", "A"), ("M2", "A"), ("M3", "A"), ("M4", "Z")],
        columns=["merchant_id", "size_band"],
    )
    chances = connect_chances(acts, merchants, as_of="2026-12-01")
    # band A: 4 of 8 = 0.5
    assert chances == {
        "M1": Decimal("0.722"),  # (4 + 2.5) / 9
        "M2": Decimal("0.278"),  # (0 + 2.5) / 9
        "M3": Decimal("0.500"),  # no history
    }  # M4: band with no history at all -> left out
