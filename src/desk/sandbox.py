"""Read-only client for the Merchant Ops sandbox API.

Only GETs live here. The routing switch and merchant marks are writes that need a person's
OK, so nothing in this module can make them. Tests pass a fake transport; they never call
the real sandbox.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from desk.config import Settings

PAGE_SIZE = 1000  # the API's maximum
RETRIES_ON_429 = 3  # the API asks for a one-second wait after a 429


@dataclass(frozen=True)
class SandboxError:
    message: str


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
) -> list[dict[str, object]] | SandboxError:
    """Every row of a paged list call, following next_cursor until it is null."""
    rows: list[dict[str, object]] = []
    query = dict(params or {}, limit=str(PAGE_SIZE))
    while True:
        response = _get(client, path, query, sleep)
        if isinstance(response, SandboxError):
            return response
        try:
            body = response.json()
            rows.extend(body["data"])
            cursor = body["next_cursor"]
        except (ValueError, KeyError, TypeError) as exc:
            return SandboxError(f"GET {path}: unexpected response ({exc})")
        if cursor is None:
            return rows
        query["cursor"] = str(cursor)


def _get(
    client: httpx.Client, path: str, query: dict[str, str], sleep: Callable[[float], None]
) -> httpx.Response | SandboxError:
    for _ in range(RETRIES_ON_429 + 1):
        try:
            response = client.get(path, params=query)
        except httpx.HTTPError as exc:
            return SandboxError(f"GET {path}: {exc}")
        if response.status_code != 429:
            break
        sleep(1.0)
    if response.status_code != 200:
        return SandboxError(f"GET {path}: HTTP {response.status_code}")
    return response
