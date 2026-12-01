import json
from collections.abc import Callable, Iterator
from decimal import Decimal
from typing import Any

import httpx
import pandas as pd
from fastapi.testclient import TestClient

from desk.app import app, get_history, get_sandbox
from desk.config import Settings
from desk.data import DataError
from desk.sandbox import SandboxError, make_client
from desk.today import History, build_rows

DATE = "2026-11-10"


def history(flags: dict[str, Any] | None = None) -> History:
    merchants = pd.DataFrame(
        {
            "merchant_id": ["M1", "M2", "M3", "M4"],
            "merchant_name": ["Alpha Spa", "Beta Bar", "Gamma Gym", "Delta Deli"],
            "size_band": ["A", "D", "A", "A"],
        }
    )
    schedules = pd.DataFrame(
        {"deal_id": ["D3-1"], "start_date": ["2026-01-01"], "end_date": [None]}
    )
    chances = {
        DATE: {
            "M1": Decimal("0.8"),
            "M2": Decimal("0.5"),
            "M3": Decimal("0.8"),
            "M4": Decimal("0.8"),
        }
    }
    return History(
        merchants=merchants,
        schedules=schedules,
        activities=pd.DataFrame(),
        reps={"R10": "Renee Walsh", "R12": "Marcus Bell"},
        flags=flags or {},
        _chances=chances,
    )


def sold_out(
    n: int, merchant: str, rep: str = "R10", band: str = "A", **extra: Any
) -> dict[str, Any]:
    return {
        "sold_out_id": f"SO-{n}",
        "deal_id": f"D{merchant[1:]}-1",
        "deal_name": f"Deal {n}",
        "merchant_id": merchant,
        "merchant_name": {
            "M1": "Alpha Spa",
            "M2": "Beta Bar",
            "M3": "Gamma Gym",
            "M4": "Delta Deli",
        }[merchant],
        "city": "Leeds",
        "size_band": band,
        "rep_id": rep,
        "rep_name": {"R10": "Renee Walsh", "R12": "Marcus Bell"}[rep],
        "do_not_contact": False,
        "team_time": f"0{n}:00",
        **extra,
    }


TODAY = [
    sold_out(1, "M2", band="D"),
    sold_out(2, "M1"),
    sold_out(3, "M3"),  # on a schedule
    sold_out(4, "M4", rep="R12"),
]


class FakeSandbox:
    def __init__(self, marks: list[dict[str, Any]] | None = None, fail: str = "") -> None:
        self.marks = marks or []
        self.fail = fail
        self.writes: list[tuple[str, str, dict[str, Any]]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/v1")
        if self.fail and path.startswith(self.fail):
            return httpx.Response(500)
        if path == "/soldouts/today":
            body = {"date": DATE, "team_time": "13:33", "data": TODAY, "next_cursor": None}
            return httpx.Response(200, json=body)
        if path == "/marks":
            return httpx.Response(200, json={"data": self.marks})  # unpaged, like the sandbox
        if request.method in ("PUT", "DELETE"):
            self.writes.append((request.method, path, json.loads(request.content or b"{}")))
            return httpx.Response(200, json={})
        return httpx.Response(404)


def client_with(sandbox: FakeSandbox | None, hist: History | DataError | None = None) -> TestClient:
    def fake_sandbox() -> Iterator[httpx.Client | SandboxError]:
        if sandbox is None:
            yield SandboxError("GROUPON_API_KEY is not set (see .env.example)")
            return
        settings = Settings(sandbox_url="http://sandbox.test/v1", api_key="k")
        yield make_client(settings, transport=httpx.MockTransport(sandbox.handler))

    get: Callable[[], History | DataError] = lambda: hist if hist is not None else history()  # noqa: E731
    app.dependency_overrides = {get_sandbox: fake_sandbox, get_history: get}
    return TestClient(app)


def test_healthz() -> None:
    assert client_with(FakeSandbox()).get("/healthz").json() == {"status": "ok"}


def test_page_orders_rows_and_shows_money_only_for_calls() -> None:
    page = client_with(FakeSandbox()).get("/").text
    assert 'name="viewport"' in page
    assert page.index("Alpha Spa") < page.index("Beta Bar")
    assert page.index("Alpha Spa") < page.index("Gamma Gym")
    assert "≈ £14" in page  # band A: £23.15 x 0.8 - £5
    assert page.count("≈ £") == 2  # Alpha and Delta only; not the band D or the scheduled deal
    assert "Auto-replenish is running" in page
    assert "4 so far" in page


def test_rep_filter() -> None:
    page = client_with(FakeSandbox()).get("/?rep=R12").text
    assert "Delta Deli" in page and "Alpha Spa" not in page
    assert '<option value="R12" selected>' in page


def test_flags_shown_escaped_and_unchecked_says_not_checked() -> None:
    flags = {
        "M1": {
            "checked": True,
            "flags": [
                {
                    "flag": "hard_to_reach",
                    "quote": "vm full <b>x</b>",
                    "source": "rep_note",
                    "date": "2025-10-07",
                }
            ],
        },
        "M2": {"checked": True, "flags": []},
        "M3": {"checked": False, "flags": [], "message": "text not checked, no network"},
    }
    page = client_with(FakeSandbox(), history(flags)).get("/").text
    assert "Hard to reach" in page and "vm full &lt;b&gt;x&lt;/b&gt;" in page
    assert "Notes: nothing flagged" in page
    assert page.count("Notes: not checked") == 2  # M3 failed, M4 never run


def test_mark_overrides_suggestion() -> None:
    marks = [
        {"merchant_id": "M1", "mark": "no_call", "reason": "owner on leave", "marked_by": "R10"}
    ]
    page = client_with(FakeSandbox(marks)).get("/").text
    assert "Marked don&#39;t call by R10: owner on leave" in page
    assert page.count("≈ £") == 1


def test_sandbox_down_shows_a_message_not_a_crash() -> None:
    response = client_with(FakeSandbox(fail="/soldouts")).get("/")
    assert response.status_code == 200
    assert "Couldn&#39;t load today&#39;s sold-outs" in response.text
    no_key = client_with(None).get("/").text
    assert "GROUPON_API_KEY is not set" in no_key
    broken = client_with(FakeSandbox(), DataError("merchants.csv: not found")).get("/").text
    assert "Couldn&#39;t load the data pack" in broken


def test_marks_unavailable_still_shows_the_list() -> None:
    page = client_with(FakeSandbox(fail="/marks")).get("/").text
    assert "Marks not shown" in page and "Alpha Spa" in page


def post_mark(sandbox: FakeSandbox, merchant: str, **form: str) -> httpx.Response:
    response: httpx.Response = client_with(sandbox).post(
        f"/marks/{merchant}", data={"rep": "R10", **form}, follow_redirects=False
    )
    return response


def test_set_and_remove_mark() -> None:
    sandbox = FakeSandbox()
    ok = post_mark(sandbox, "M1", mark="no_call", reason="owner on leave", marked_by="R10")
    assert ok.status_code == 303 and "done=M1" in ok.headers["location"]
    removed = post_mark(sandbox, "M1", mark="remove", reason="back now", marked_by="R10")
    assert removed.status_code == 303
    assert sandbox.writes == [
        (
            "PUT",
            "/merchants/M1/mark",
            {"mark": "no_call", "reason": "owner on leave", "marked_by": "R10"},
        ),
        ("DELETE", "/merchants/M1/mark", {"reason": "R10: back now"}),
    ]


def test_bad_mark_input_is_refused_without_a_write() -> None:
    sandbox = FakeSandbox()
    cases = [
        ("M1", {"mark": "vip", "reason": "because", "marked_by": "R10"}, "Pick+a+mark"),
        ("M1", {"mark": "no_call", "reason": "x", "marked_by": "R10"}, "Say+why"),
        ("M1", {"mark": "no_call", "reason": "on leave", "marked_by": "R99"}, "Say+who"),
        ("M9", {"mark": "no_call", "reason": "on leave", "marked_by": "R10"}, "Unknown+merchant"),
    ]
    for merchant, form, message in cases:
        response = post_mark(sandbox, merchant, **form)
        assert message in response.headers["location"]
    assert sandbox.writes == []


def test_failed_write_is_reported() -> None:
    response = post_mark(
        FakeSandbox(fail="/merchants"), "M1", mark="no_call", reason="on leave", marked_by="R10"
    )
    assert "Mark+not+saved" in response.headers["location"]


def test_unknown_band_gives_no_suggestion_not_an_error() -> None:
    rows = build_rows([sold_out(1, "M1", band="Z")], DATE, history(), {})
    assert rows[0].action is None and rows[0].label == "No suggestion"


def test_size_is_said_in_plain_words() -> None:
    page = client_with(FakeSandbox()).get("/").text
    assert "size A (largest)" in page and "size D (smallest)" in page
    assert "band A" not in page


def stop_flag(date: str) -> dict[str, Any]:
    quote = "I know - leave it. T"
    return {
        "checked": True,
        "flags": [{"flag": "wont_restock", "quote": quote, "source": "alert_reply", "date": date}],
    }


def test_recent_dont_flag_turns_call_into_check_notes() -> None:
    rows = build_rows([sold_out(1, "M1")], DATE, history({"M1": stop_flag("2026-09-23")}), {})
    assert rows[0].label == "Check notes first" and rows[0].worth is None
    assert "I know - leave it. T" in rows[0].reason and "2026-09-23" in rows[0].reason


def test_old_dont_flag_leaves_call_alone() -> None:
    rows = build_rows([sold_out(1, "M1")], DATE, history({"M1": stop_flag("2025-12-01")}), {})
    assert rows[0].label == "Call" and rows[0].worth == "£14"


def test_check_notes_only_replaces_call() -> None:
    # M3 is on a schedule: "Skip: automated" stays even with a recent flag.
    rows = build_rows([sold_out(3, "M3")], DATE, history({"M3": stop_flag("2026-10-01")}), {})
    assert rows[0].label == "Skip: automated"
