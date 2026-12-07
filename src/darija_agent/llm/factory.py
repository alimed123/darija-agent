"""Pick an LLM provider from environment variables. Free tiers are first-class.

Presets (``DARIJA_PROVIDER`` / key variable / default model):

* ``gemini``     - ``GEMINI_API_KEY``     - ``gemini-3.5-flash-lite`` (Google AI Studio free tier)
* ``groq``       - ``GROQ_API_KEY``       - ``openai/gpt-oss-120b`` (Groq free plan)
* ``openrouter`` - ``OPENROUTER_API_KEY`` - ``google/gemma-4-31b-it:free``
* ``ollama``     - no key, local          - ``qwen3.5:9b`` (``OLLAMA_HOST`` to point elsewhere)
* ``openai``     - ``OPENAI_API_KEY``     - ``gpt-4o-mini`` (paid)
* ``custom``     - ``DARIJA_API_KEY``     - ``DARIJA_MODEL`` at ``DARIJA_BASE_URL``
* ``mock``       - no key, offline, deterministic

When ``DARIJA_PROVIDER`` is unset (or ``auto``), the first provider whose key is present
wins, free ones first (Gemini, Groq, OpenRouter, then OpenAI); with no key at all you get
the mock. ``DARIJA_MODEL`` overrides the model and ``DARIJA_RPM`` throttles requests per
minute (free tiers default to a conservative value so evals don't trip 429s).

Model names were checked against each provider's docs/model list in December 2026;
free-tier line-ups change often, so override with ``DARIJA_MODEL`` when needed.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

from darija_agent.llm.base import LLMProvider
from darija_agent.llm.mock import MockProvider
from darija_agent.llm.openai_compat import OpenAICompatProvider


@dataclass(frozen=True, slots=True)
class ProviderPreset:
    base_url: str
    key_env: str | None
    default_model: str
    free: bool
    rpm: float | None  # client-side throttle; None = unthrottled
    key_url: str = ""
    alt_models: tuple[str, ...] = ()


PRESETS: dict[str, ProviderPreset] = {
    "gemini": ProviderPreset(
        "https://generativelanguage.googleapis.com/v1beta/openai",
        "GEMINI_API_KEY",
        "gemini-3.5-flash-lite",
        free=True,
        rpm=10,
        key_url="https://aistudio.google.com/apikey",
        alt_models=("gemini-3.8-flash", "gemini-3.6-flash", "gemini-flash-latest"),
    ),
    "groq": ProviderPreset(
        "https://api.groq.com/openai/v1",
        "GROQ_API_KEY",
        "openai/gpt-oss-120b",
        free=True,
        rpm=30,
        key_url="https://console.groq.com/keys",
        alt_models=("openai/gpt-oss-20b", "qwen/qwen3.8-27b"),
    ),
    "openrouter": ProviderPreset(
        "https://openrouter.ai/api/v1",
        "OPENROUTER_API_KEY",
        "google/gemma-4-31b-it:free",
        free=True,
        rpm=20,
        key_url="https://openrouter.ai/settings/keys",
        alt_models=("nvidia/nemotron-3-ultra-550b-a55b:free", "google/gemma-4-26b-a4b-it:free"),
    ),
    "ollama": ProviderPreset(
        "http://localhost:11434/v1",
        None,
        "qwen3.5:9b",
        free=True,
        rpm=None,
        key_url="https://ollama.com/download",
        alt_models=("qwen2.5:7b", "gemma4:12b"),
    ),
    "openai": ProviderPreset(
        "https://api.openai.com/v1", "OPENAI_API_KEY", "gpt-4o-mini", free=False, rpm=None
    ),
    "custom": ProviderPreset("", "DARIJA_API_KEY", "", free=False, rpm=None),
}
AUTO_ORDER = ("gemini", "groq", "openrouter", "openai")
FREE_PROVIDERS = tuple(n for n, p in PRESETS.items() if p.free)


class ProviderConfigError(ValueError):
    pass


def detect_provider_name(env: Mapping[str, str] | None = None) -> str:
    env = os.environ if env is None else env
    explicit = env.get("DARIJA_PROVIDER", "").strip().lower()
    if explicit and explicit != "auto":
        return explicit
    for name in AUTO_ORDER:
        key_env = PRESETS[name].key_env
        if key_env and env.get(key_env):
            return name
    return "mock"


def provider_from_env(
    env: Mapping[str, str] | None = None, *, name: str | None = None, model: str | None = None
) -> LLMProvider:
    """Build the provider described by ``env`` (defaults to ``os.environ``)."""
    env = os.environ if env is None else env
    name = (name or detect_provider_name(env)).lower()
    if name == "mock":
        return MockProvider()
    if name not in PRESETS:
        choices = ", ".join(["mock", *PRESETS])
        raise ProviderConfigError(f"unknown provider {name!r}; choose one of {choices}")
    preset = PRESETS[name]
    base_url = (
        (env.get("DARIJA_BASE_URL") or preset.base_url)
        if name in ("custom", "ollama")
        else preset.base_url
    )
    if name == "ollama" and env.get("OLLAMA_HOST") and not env.get("DARIJA_BASE_URL"):
        base_url = env["OLLAMA_HOST"].rstrip("/") + "/v1"
    if not base_url:
        raise ProviderConfigError("DARIJA_BASE_URL is required for the custom provider")
    api_key = env.get(preset.key_env) if preset.key_env else None
    if preset.key_env and not api_key and name != "custom":
        hint = f" (get a free key at {preset.key_url})" if preset.key_url else ""
        raise ProviderConfigError(f"{preset.key_env} is not set{hint}")
    chosen_model = model or env.get("DARIJA_MODEL") or preset.default_model
    if not chosen_model:
        raise ProviderConfigError("DARIJA_MODEL is required for the custom provider")
    headers: dict[str, str] = {}
    if name == "openrouter":
        headers = {
            "HTTP-Referer": "https://github.com/alimed123/darija-agent",
            "X-Title": "darija-agent",
        }
    rpm_env = env.get("DARIJA_RPM")
    rpm = float(rpm_env) if rpm_env else preset.rpm
    return OpenAICompatProvider(
        name=name,
        base_url=base_url,
        model=chosen_model,
        api_key=api_key,
        timeout=float(env.get("DARIJA_LLM_TIMEOUT", "60")),
        max_retries=int(env.get("DARIJA_LLM_RETRIES", "5" if preset.free else "3")),
        requests_per_minute=rpm if rpm and rpm > 0 else None,
        extra_headers=headers,
    )
