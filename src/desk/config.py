"""Settings read from the environment. Nothing here reads key files directly."""

import os
from dataclasses import dataclass

DEFAULT_SANDBOX_URL = "https://desk-production-6adc.up.railway.app/api/sandbox/v1"


@dataclass(frozen=True)
class Settings:
    sandbox_url: str
    api_key: str | None


def load_settings(env: dict[str, str] | None = None) -> Settings:
    source = os.environ if env is None else env
    return Settings(
        sandbox_url=source.get("SANDBOX_URL", DEFAULT_SANDBOX_URL).rstrip("/"),
        api_key=source.get("GROUPON_API_KEY") or None,
    )
