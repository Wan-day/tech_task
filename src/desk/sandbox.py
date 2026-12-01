"""Client for the Merchant Ops sandbox API.

Reads, plus one kind of write: a rep's mark on a merchant (set or remove), made from the rep
page. The routing switch is Greg's call, so nothing in this module can change it. Tests pass
a fake transport; they never call the real sandbox.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from desk.config import Settings

PAGE_SIZE = 1000  # the API's maximum
RETRIES_ON_429 = 3  # the API asks for a one-second wait after a 429


@dataclass(frozen=True)
class SandboxError:
    message: str


@dataclass(frozen=True)
class Today:
    date: str  # the team's date, YYYY-MM-DD
    team_time: str  # HH:MM on the team's clock
    sold_outs: list[dict[str, Any]]


def make_client(
    settings: Settings, transport: httpx.BaseTransport | None = None
) -> httpx.Client | SandboxError:
    if settings.api_key is None:
        return SandboxError("GROUPON_API_KEY is not set (see .env.example)")
    return httpx.Client(
        base_url=settings.sandbox_url,
        headers={"Authorization": f"Bearer {settings.api_key}"},
        timeout=httpx.Timeout(10.0),
        transport=transport,
    )


def fetch_all(
    client: httpx.Client,
    path: str,
    params: dict[str, str] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> list[dict[str, Any]] | SandboxError:
    """Every row of a paged list call, following next_cursor until it is null."""
    pages = _pages(client, path, params, sleep)
    if isinstance(pages, SandboxError):
        return pages
    return [row for page in pages for row in page["data"]]


def fetch_today(
    client: httpx.Client, sleep: Callable[[float], None] = time.sleep
) -> Today | SandboxError:
    """Today's sold-outs on the team's clock, with the team's date and time."""
    pages = _pages(client, "/soldouts/today", None, sleep)
    if isinstance(pages, SandboxError):
        return pages
    first = pages[0]
    if not isinstance(first.get("date"), str):
        return SandboxError("GET /soldouts/today: no date in the response")
    return Today(
        date=first["date"],
        team_time=str(first.get("team_time", "")),
        sold_outs=[row for page in pages for row in page["data"]],
    )


def put_mark(
    client: httpx.Client, merchant_id: str, mark: str, reason: str, marked_by: str
) -> SandboxError | None:
    body = {"mark": mark, "reason": reason, "marked_by": marked_by}
    response = _send(client, "PUT", f"/merchants/{merchant_id}/mark", json=body)
    return response if isinstance(response, SandboxError) else None


def delete_mark(client: httpx.Client, merchant_id: str, reason: str) -> SandboxError | None:
    response = _send(client, "DELETE", f"/merchants/{merchant_id}/mark", json={"reason": reason})
    return response if isinstance(response, SandboxError) else None


def _pages(
    client: httpx.Client,
    path: str,
    params: dict[str, str] | None,
    sleep: Callable[[float], None],
) -> list[dict[str, Any]] | SandboxError:
    pages: list[dict[str, Any]] = []
    query = dict(params or {}, limit=str(PAGE_SIZE))
    while True:
        response = _send(client, "GET", path, params=query, sleep=sleep)
        if isinstance(response, SandboxError):
            return response
        try:
            body = response.json()
            if not isinstance(body["data"], list):
                raise TypeError("data is not a list")
            cursor = body.get("next_cursor")  # unpaged calls (GET /marks) leave it out
        except (ValueError, KeyError, TypeError) as exc:
            return SandboxError(f"GET {path}: unexpected response ({exc})")
        pages.append(body)
        if cursor is None:
            return pages
        query["cursor"] = str(cursor)


def _send(
    client: httpx.Client,
    method: str,
    path: str,
    params: dict[str, str] | None = None,
    json: dict[str, str] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> httpx.Response | SandboxError:
    for _ in range(RETRIES_ON_429 + 1):
        try:
            response = client.request(method, path, params=params, json=json)
        except httpx.HTTPError as exc:
            return SandboxError(f"{method} {path}: couldn't reach the sandbox ({exc})")
        if response.status_code != 429:
            break
        sleep(1.0)
    if response.status_code == 404 and method == "DELETE":
        return SandboxError("there is no mark to remove")
    if not 200 <= response.status_code < 300:
        return SandboxError(f"{method} {path}: HTTP {response.status_code}")
    return response
