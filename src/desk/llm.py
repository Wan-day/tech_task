"""Calls to the LLM through the sandbox gateway, with a cache and a spend stop.

- Every response is cached by a hash of the request, so a re-run costs nothing.
- Every paid call is logged with its tokens and cost (USD). New calls stop at
  BUDGET_STOP_USD so the product never reaches the gateway's hard cap.
- Failures come back as LLMError, never an exception. With no network the message is
  the one the rep page shows: "text not checked, no network".
Tests pass a fake transport; they never call the real gateway.
"""

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx

from desk.config import Settings

MODEL = "claude-sonnet-5-5"
# USD per million tokens (input, output). Cache reads/writes are not used.
PRICES = {MODEL: (Decimal("2.00"), Decimal("10.00"))}
BUDGET_STOP_USD = Decimal("15")
NO_NETWORK = "text not checked, no network"
RETRIES = 3  # on 429 / 503, waiting Retry-After (or 2 s)


@dataclass(frozen=True)
class LLMError:
    message: str


def cost_usd(model: str, usage: dict[str, Any]) -> Decimal:
    price_in, price_out = PRICES[model]
    tokens_in = int(usage.get("input_tokens", 0))
    tokens_out = int(usage.get("output_tokens", 0))
    return (tokens_in * price_in + tokens_out * price_out) / 1_000_000


def request_key(request: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()


class Gateway:
    def __init__(
        self,
        settings: Settings,
        cache_dir: Path,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        budget_stop: Decimal = BUDGET_STOP_USD,
    ) -> None:
        self._settings = settings
        self._cache_dir = cache_dir
        self._transport = transport
        self._sleep = sleep
        self._budget_stop = budget_stop
        self.calls = 0  # paid calls made by this instance
        self.cache_hits = 0

    @property
    def spend_log(self) -> Path:
        return self._cache_dir / "spend.jsonl"

    def spent(self) -> Decimal:
        if not self.spend_log.exists():
            return Decimal(0)
        return sum(
            (Decimal(json.loads(line)["usd"]) for line in self.spend_log.read_text().splitlines()),
            Decimal(0),
        )

    def create(self, request: dict[str, Any]) -> dict[str, Any] | LLMError:
        """POST /llm/v1/messages, or the cached response to the same request."""
        key = request_key(request)
        cached = self._cache_dir / f"{key}.json"
        if cached.exists():
            self.cache_hits += 1
            body: dict[str, Any] = json.loads(cached.read_text())
            return body
        if self._settings.api_key is None:
            return LLMError("text not checked, no API key")
        if self.spent() >= self._budget_stop:
            return LLMError(f"text not checked, LLM spend stop (USD {self._budget_stop}) reached")

        response = self._post(request)
        if isinstance(response, LLMError):
            return response
        try:
            body = response.json()
            usd = cost_usd(str(request["model"]), body.get("usage", {}))
        except (ValueError, KeyError, TypeError) as exc:
            return LLMError(f"text not checked, bad response from the gateway ({exc})")
        self.calls += 1
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        with self.spend_log.open("a") as log:
            entry = {
                "at": datetime.now(UTC).isoformat(timespec="seconds"),
                "key": key,
                "model": request["model"],
                "input_tokens": body.get("usage", {}).get("input_tokens", 0),
                "output_tokens": body.get("usage", {}).get("output_tokens", 0),
                "usd": str(usd),
            }
            log.write(json.dumps(entry) + "\n")
        if body.get("stop_reason") == "end_turn":
            cached.write_text(json.dumps(body))  # only cache complete answers
        return body

    def _post(self, request: dict[str, Any]) -> httpx.Response | LLMError:
        headers = {
            "Authorization": f"Bearer {self._settings.api_key}",
            "x-api-key": str(self._settings.api_key),
            "anthropic-version": "2023-06-01",
        }
        url = f"{self._settings.sandbox_url}/llm/v1/messages"
        with httpx.Client(timeout=httpx.Timeout(120.0), transport=self._transport) as client:
            for attempt in range(RETRIES + 1):
                try:
                    response = client.post(url, json=request, headers=headers)
                except httpx.ConnectError, httpx.ConnectTimeout:
                    return LLMError(NO_NETWORK)
                except httpx.HTTPError as exc:
                    return LLMError(f"text not checked, gateway error ({exc})")
                if response.status_code in (429, 503) and attempt < RETRIES:
                    self._sleep(float(response.headers.get("retry-after", "2")))
                    continue
                break
        if response.status_code == 402:
            return LLMError("text not checked, LLM budget used up")
        if response.status_code != 200:
            return LLMError(f"text not checked, gateway HTTP {response.status_code}")
        return response
