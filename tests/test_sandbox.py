import json

import httpx

from desk.config import Settings
from desk.sandbox import SandboxError, fetch_all, make_client
from desk.schedules import compare, from_api

SETTINGS = Settings(sandbox_url="http://sandbox.test/v1", api_key="test-key")


def client_for(handler: object) -> httpx.Client:
    client = make_client(SETTINGS, transport=httpx.MockTransport(handler))  # type: ignore[arg-type]
    assert isinstance(client, httpx.Client)
    return client


def page(data: list[dict[str, object]], cursor: str | None) -> httpx.Response:
    return httpx.Response(200, json={"data": data, "next_cursor": cursor, "total": 3})


def test_no_key_is_an_error() -> None:
    result = make_client(Settings(sandbox_url="http://x", api_key=None))
    assert isinstance(result, SandboxError)


def test_follows_cursor_and_sends_key() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if "cursor" not in request.url.params:
            return page([{"id": 1}, {"id": 2}], "c2")
        return page([{"id": 3}], None)

    rows = fetch_all(client_for(handler), "/automation/schedules")
    assert rows == [{"id": 1}, {"id": 2}, {"id": 3}]
    assert seen[0].headers["Authorization"] == "Bearer test-key"
    assert seen[0].url.params["limit"] == "1000"
    assert seen[1].url.params["cursor"] == "c2"


def test_waits_and_retries_after_429() -> None:
    calls = iter([httpx.Response(429), page([{"id": 1}], None)])
    waits: list[float] = []
    rows = fetch_all(client_for(lambda _r: next(calls)), "/x", sleep=waits.append)
    assert rows == [{"id": 1}]
    assert waits == [1.0]


def test_http_error_and_bad_body_are_errors() -> None:
    assert isinstance(fetch_all(client_for(lambda _r: httpx.Response(401)), "/x"), SandboxError)
    bad = fetch_all(client_for(lambda _r: httpx.Response(200, content=b"nope")), "/x")
    assert isinstance(bad, SandboxError)


def test_from_api_matches_export_shape() -> None:
    rows: list[dict[str, object]] = [
        {
            "schedule_id": "AR-1",
            "deal_id": "D1",
            "start_date": "2026-09-01",
            "end_date": None,
            "top_up_qty": 7,
            "extra": "ignored",
        },
    ]
    df = from_api(rows)
    assert list(df.columns)[:3] == ["schedule_id", "deal_id", "merchant_id"]
    assert df.loc[0, "top_up_qty"] == "7"
    assert df["end_date"].isna().all()
    assert "extra" not in df.columns
    json.dumps(df.where(df.notna(), None).to_dict("records"))  # plain values only


def test_compare_finds_new_dropped_and_ended() -> None:
    export = from_api(
        [
            {"schedule_id": "AR-1", "start_date": "2026-01-01", "end_date": None},
            {"schedule_id": "AR-2", "start_date": "2026-08-01", "end_date": None},
        ]
    )
    live = from_api(
        [
            {"schedule_id": "AR-1", "start_date": "2026-01-01", "end_date": "2026-11-20"},
            {"schedule_id": "AR-3", "start_date": "2026-11-15", "end_date": None},
        ]
    )
    diff = compare(export, live)
    assert list(diff.only_live["schedule_id"]) == ["AR-3"]
    assert list(diff.only_export["schedule_id"]) == ["AR-2"]
    assert list(diff.end_date_changed["schedule_id"]) == ["AR-1"]
    assert (diff.export_latest_start, diff.live_latest_start) == ("2026-08-01", "2026-11-15")
