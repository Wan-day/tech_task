import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx

from desk.config import Settings
from desk.flags import build_request, detect, validate
from desk.llm import NO_NETWORK, Gateway, LLMError
from desk.texts import TextItem, fix_mojibake, load_texts

FIXTURES = Path(__file__).parent / "fixtures"
SETTINGS = Settings(sandbox_url="http://sandbox.test/v1", api_key="test-key")

ITEMS = [
    TextItem("N-1", "rep_note", "2025-03-01", "Dean never picks up, voicemail every time."),
    TextItem(
        "DAR-1", "alert_reply", "2025-06-01", "Yes top up please, we\u2019ve got room for 40."
    ),
]


def answer(flags: list[dict[str, str]], stop: str = "end_turn") -> dict[str, Any]:
    return {
        "stop_reason": stop,
        "content": [{"type": "text", "text": json.dumps({"flags": flags})}],
        "usage": {"input_tokens": 1000, "output_tokens": 200},
    }


def flag(name: str, item: str, quote: str) -> dict[str, str]:
    return {"flag": name, "item_id": item, "quote": quote, "why": "because"}


class FakeLLM:
    def __init__(self, response: dict[str, Any] | LLMError) -> None:
        self.response = response
        self.requests: list[dict[str, Any]] = []

    def create(self, request: dict[str, Any]) -> dict[str, Any] | LLMError:
        self.requests.append(request)
        return self.response


# Text cleaning


def test_fix_mojibake() -> None:
    assert fix_mojibake("Weâ€™re closed") == "We\u2019re closed"
    assert fix_mojibake("cap at Â£5") == "cap at £5"
    assert fix_mojibake("plain text") == "plain text"


def test_load_texts_drops_replays_and_sorts(tmp_path: Path) -> None:
    for name in ["rep_notes.csv", "deal_alert_replies.csv", "reviews.csv", "refunds.csv"]:
        (tmp_path / name).write_text((FIXTURES / "texts" / name).read_text())
    texts = load_texts(tmp_path, {"M1"})
    assert not isinstance(texts, Exception) and isinstance(texts, dict)
    items = texts["M1"]
    assert [i.item_id for i in items] == ["N-1", "RF-1", "DAR-1", "RV-1"]  # N-2 is a replay
    assert items[2].text == "We\u2019re full till March"
    assert items[1].source == "refund_reason"


# Validation of the model's answer


def test_keeps_flag_with_exact_quote() -> None:
    kept, dropped = validate({"flags": [flag("hard_to_reach", "N-1", "never picks up")]}, ITEMS)
    assert dropped == 0
    assert kept[0].flag == "hard_to_reach" and kept[0].date == "2025-03-01"


def test_quote_matching_ignores_curly_quotes_and_case() -> None:
    raw = {"flags": [flag("wants_call", "DAR-1", "YES TOP UP please, we've got room")]}
    kept, _ = validate(raw, ITEMS)
    assert kept and kept[0].item_id == "DAR-1"


def test_wrong_item_id_is_repointed_to_the_item_with_the_quote() -> None:
    kept, _ = validate({"flags": [flag("hard_to_reach", "DAR-1", "voicemail every time")]}, ITEMS)
    assert kept[0].item_id == "N-1"


def test_drops_invented_quote_unknown_flag_short_quote_and_repeats() -> None:
    raw = {
        "flags": [
            flag("hard_to_reach", "N-1", "owner refuses all calls"),  # not in the text
            flag("call_now_or_else", "N-1", "never picks up"),  # not a flag we defined
            flag("hard_to_reach", "N-1", "Dean"),  # too short to be evidence
            flag("hard_to_reach", "N-1", "never picks up"),
            flag("hard_to_reach", "N-1", "voicemail every time"),  # second of the same type
        ]
    }
    kept, dropped = validate(raw, ITEMS)
    assert len(kept) == 1 and dropped == 4


def test_garbage_answer_gives_no_flags() -> None:
    assert validate("not a dict", ITEMS) == ([], 0)
    assert validate({"flags": "nope"}, ITEMS) == ([], 0)


# detect()


def test_detect_returns_checked_flags() -> None:
    llm = FakeLLM(answer([flag("wants_call", "DAR-1", "Yes top up please")]))
    result = detect("M1", "Kirkgate", ITEMS, llm)
    assert result.checked and [f.flag for f in result.flags] == ["wants_call"]
    request = llm.requests[0]
    assert (
        '<item id="N-1" source="rep_note" date="2025-03-01">' in request["messages"][0]["content"]
    )
    assert request["output_config"]["format"]["type"] == "json_schema"


def test_detect_without_text_makes_no_call() -> None:
    llm = FakeLLM(answer([]))
    assert detect("M1", "X", [], llm).checked
    assert llm.requests == []


def test_detect_reports_errors_and_cut_off_answers() -> None:
    offline = detect("M1", "X", ITEMS, FakeLLM(LLMError(NO_NETWORK)))
    assert not offline.checked and offline.message == "text not checked, no network"
    cut = detect("M1", "X", ITEMS, FakeLLM(answer([], stop="max_tokens")))
    assert not cut.checked and "max_tokens" in cut.message


# Gateway: cache, spend log, stop, errors


def gateway(tmp_path: Path, handler: Any, **kwargs: Any) -> Gateway:
    return Gateway(
        SETTINGS, tmp_path, transport=httpx.MockTransport(handler), sleep=lambda _s: None, **kwargs
    )


def test_gateway_caches_and_logs_cost(tmp_path: Path) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=answer([]))

    gw = gateway(tmp_path, handler)
    request = build_request("X", ITEMS)
    assert not isinstance(gw.create(request), LLMError)
    assert not isinstance(gw.create(request), LLMError)
    assert len(seen) == 1 and gw.calls == 1 and gw.cache_hits == 1
    assert str(seen[0].url) == "http://sandbox.test/v1/llm/v1/messages"
    assert seen[0].headers["Authorization"] == "Bearer test-key"
    # 1000 in x $2/M + 200 out x $10/M
    assert gw.spent() == Decimal("0.004")


def test_gateway_stops_at_budget(tmp_path: Path) -> None:
    gw = gateway(
        tmp_path, lambda _r: httpx.Response(200, json=answer([])), budget_stop=Decimal("0.004")
    )
    assert not isinstance(gw.create(build_request("A", ITEMS)), LLMError)
    stopped = gw.create(build_request("B", ITEMS))
    assert isinstance(stopped, LLMError) and "spend stop" in stopped.message


def test_gateway_no_network(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)

    result = gateway(tmp_path, handler).create(build_request("X", ITEMS))
    assert result == LLMError("text not checked, no network")


def test_gateway_retries_then_reports_http_errors(tmp_path: Path) -> None:
    calls = iter(
        [httpx.Response(429, headers={"retry-after": "1"}), httpx.Response(200, json=answer([]))]
    )
    assert not isinstance(
        gateway(tmp_path, lambda _r: next(calls)).create(build_request("X", ITEMS)), LLMError
    )
    broke = gateway(tmp_path / "b", lambda _r: httpx.Response(402)).create(
        build_request("X", ITEMS)
    )
    assert isinstance(broke, LLMError) and "budget" in broke.message


def test_gateway_without_key_makes_no_call(tmp_path: Path) -> None:
    gw = Gateway(Settings(sandbox_url="http://x", api_key=None), tmp_path)
    assert gw.create(build_request("X", ITEMS)) == LLMError("text not checked, no API key")


def test_incomplete_answer_is_not_cached(tmp_path: Path) -> None:
    gw = gateway(tmp_path, lambda _r: httpx.Response(200, json=answer([], stop="max_tokens")))
    gw.create(build_request("X", ITEMS))
    gw.create(build_request("X", ITEMS))
    assert gw.calls == 2
