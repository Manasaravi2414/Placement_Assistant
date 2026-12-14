from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


WORKSPACE_ROOT = Path(__file__).resolve().parents[1]


class LLMProvider(Protocol):
    """Interface for a future model adapter; implementations must opt in explicitly."""

    def generate(self, prompt: str) -> str:
        """Return generated text for a prompt."""


class DisabledLLMProvider:
    """Default provider that deliberately performs no network or model calls."""

    def generate(self, prompt: str) -> str:
        raise RuntimeError(
            "LLM calls are disabled. Configure a provider explicitly before enabling them."
        )


@dataclass(frozen=True)
class LLMProviderConfig:
    provider: str = "disabled"
    api_key: str = ""
    model: str = ""
    base_url: str = ""

    @classmethod
    def load(cls, env_file: Path | None = None) -> LLMProviderConfig:
        values: dict[str, str] = {}
        path = env_file or WORKSPACE_ROOT / ".env"
        if path.is_file():
            for line in path.read_text(encoding="utf-8").splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#") or "=" not in stripped:
                    continue
                key, value = stripped.split("=", 1)
                key = key.strip()
                value = value.strip().strip("\"'")
                if key.startswith("LLM_"):
                    values[key] = value
        provider = os.environ.get("LLM_PROVIDER", values.get("LLM_PROVIDER", "disabled")).lower()
        if provider not in {"disabled", "groq", "openai"}:
            raise ValueError("LLM_PROVIDER must be disabled, groq, or openai.")
        return cls(
            provider=provider,
            api_key=os.environ.get("LLM_API_KEY", values.get("LLM_API_KEY", "")),
            model=os.environ.get("LLM_MODEL", values.get("LLM_MODEL", "")),
            base_url=os.environ.get("LLM_BASE_URL", values.get("LLM_BASE_URL", "")),
        )


def get_provider(config: LLMProviderConfig | None = None) -> LLMProvider:
    settings = config or LLMProviderConfig.load()
    if settings.provider == "disabled":
        return DisabledLLMProvider()
    raise RuntimeError(
        f"The {settings.provider} adapter is not implemented. No external calls were made."
    )
