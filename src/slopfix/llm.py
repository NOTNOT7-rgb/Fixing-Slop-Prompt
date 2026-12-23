"""Optional stdlib-only LLM refinement for PromptSpec objects."""

from __future__ import annotations

import json
import os
import re
from typing import Any
import urllib.error
import urllib.request

from slopfix.analyzer import VALID_TASK_TYPES
from slopfix.schema import PromptSpec

_PROVIDER_ENV_VARS: dict[str, str] = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
}

_DEFAULT_MODELS: dict[str, str] = {
    "openai": "gpt-4o-mini",
    "anthropic": "claude-sonnet-4-20250514",
    "gemini": "gemini-2.0-flash",
}

_VALID_RISK_LEVELS = {"low", "medium", "high"}

_SYSTEM_INSTRUCTION = (
    "You are a senior software engineer refining a structured coding specification. "
    "Return ONLY a single valid JSON object (no prose, no markdown fences) containing "
    "these keys: intent (str), summary (str), task_type (one of: feature, bugfix, "
    "refactor, test, docs, review, infra, research), scope (list[str]), "
    "requirements (list[str]), constraints (list[str]), acceptance_criteria (list[str]), "
    "ambiguities (list[str]), assumptions (list[str]), files_mentioned (list[str]), "
    "tech_stack (list[str]), risk_level (one of: low, medium, high). "
    "Keep it concrete, minimal, and faithful to the original prompt."
)


def list_available_providers() -> list[str]:
    """Return LLM provider names whose API key env var is currently set.

    Never reads into logs or exposes secret values.
    """
    available: list[str] = []
    for provider, env_var in _PROVIDER_ENV_VARS.items():
        if os.environ.get(env_var, "").strip():
            available.append(provider)
    return available


def _extract_json_object(text: str) -> dict[str, Any]:
    """Extract and parse a JSON object from an LLM response string."""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped, flags=re.IGNORECASE)
        stripped = re.sub(r"\s*```$", "", stripped)
        stripped = stripped.strip()

    try:
        parsed = json.loads(stripped)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    match = re.search(r"\{.*\}", stripped, flags=re.DOTALL)
    if match:
        parsed = json.loads(match.group(0))
        if isinstance(parsed, dict):
            return parsed

    raise RuntimeError("LLM response did not contain a valid JSON object.")


def _post_json(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: int) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url=url,
        data=body,
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"LLM API request failed with HTTP {exc.code}: {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"LLM API request failed: {exc.reason}") from exc
    except TimeoutError as exc:
        raise RuntimeError("LLM API request timed out.") from exc

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError("LLM API returned non-JSON HTTP response.") from exc
    if not isinstance(data, dict):
        raise RuntimeError("Unexpected LLM API response shape.")
    return data


def _call_openai(prompt_text: str, api_key: str, model: str, timeout: int) -> str:
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/")
    if base_url.endswith("/chat/completions"):
        url = base_url
    else:
        url = f"{base_url}/chat/completions"

    payload = {
        "model": model,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": _SYSTEM_INSTRUCTION},
            {"role": "user", "content": prompt_text},
        ],
    }
    data = _post_json(url, payload, {"Authorization": f"Bearer {api_key}"}, timeout)
    try:
        return str(data["choices"][0]["message"]["content"])
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("OpenAI-compatible response missing choices[0].message.content.") from exc


def _call_anthropic(prompt_text: str, api_key: str, model: str, timeout: int) -> str:
    url = "https://api.anthropic.com/v1/messages"
    payload = {
        "model": model,
        "max_tokens": 1200,
        "temperature": 0.1,
        "system": _SYSTEM_INSTRUCTION,
        "messages": [{"role": "user", "content": prompt_text}],
    }
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    }
    data = _post_json(url, payload, headers, timeout)
    content = data.get("content")
    if isinstance(content, list):
        text_parts = [str(block.get("text", "")) for block in content if isinstance(block, dict) and block.get("type") == "text"]
        if text_parts:
            return "\n".join(text_parts)
    raise RuntimeError("Anthropic response missing text content blocks.")


def _call_gemini(prompt_text: str, api_key: str, model: str, timeout: int) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": _SYSTEM_INSTRUCTION}]},
        "contents": [{"parts": [{"text": prompt_text}]}],
        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
    }
    headers = {"x-goog-api-key": api_key}
    data = _post_json(url, payload, headers, timeout)
    try:
        return str(data["candidates"][0]["content"]["parts"][0]["text"])
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("Gemini response missing candidates[0].content.parts[0].text.") from exc


def _clean_str_list(value: Any, fallback: list[str]) -> list[str]:
    if not isinstance(value, list):
        return list(fallback)
    cleaned = [str(item).strip() for item in value if isinstance(item, (str, int, float)) and str(item).strip()]
    return cleaned if cleaned else list(fallback)


def _merge_spec(original: PromptSpec, updates: dict[str, Any]) -> PromptSpec:
    intent = str(updates["intent"]).strip() if isinstance(updates.get("intent"), str) and updates["intent"].strip() else original.intent
    summary = str(updates["summary"]).strip() if isinstance(updates.get("summary"), str) and updates["summary"].strip() else original.summary

    task_type_raw = str(updates.get("task_type", "")).strip().lower()
    task_type = task_type_raw if task_type_raw in VALID_TASK_TYPES else original.task_type

    risk_raw = str(updates.get("risk_level", "")).strip().lower()
    risk_level = risk_raw if risk_raw in _VALID_RISK_LEVELS else original.risk_level

    return PromptSpec(
        raw_prompt=original.raw_prompt,
        intent=intent,
        summary=summary,
        task_type=task_type,
        scope=_clean_str_list(updates.get("scope"), original.scope),
        requirements=_clean_str_list(updates.get("requirements"), original.requirements),
        constraints=_clean_str_list(updates.get("constraints"), original.constraints),
        acceptance_criteria=_clean_str_list(updates.get("acceptance_criteria"), original.acceptance_criteria),
        ambiguities=_clean_str_list(updates.get("ambiguities"), original.ambiguities),
        assumptions=_clean_str_list(updates.get("assumptions"), original.assumptions),
        context_hints=dict(original.context_hints),
        files_mentioned=_clean_str_list(updates.get("files_mentioned"), original.files_mentioned),
        tech_stack=_clean_str_list(updates.get("tech_stack"), original.tech_stack),
        risk_level=risk_level,
    )


def refine_with_llm(
    spec: PromptSpec,
    provider: str | None = None,
    model: str | None = None,
    timeout: int = 30,
) -> PromptSpec:
    """Optionally refine a PromptSpec via an external LLM API using stdlib urllib."""
    available = list_available_providers()
    if provider is None:
        if not available:
            raise RuntimeError(
                "No LLM provider API key configured. Set one of: "
                "OPENAI_API_KEY, ANTHROPIC_API_KEY, or GEMINI_API_KEY."
            )
        selected_provider = available[0]
    else:
        selected_provider = provider.strip().lower()
        if selected_provider not in _PROVIDER_ENV_VARS:
            valid = ", ".join(sorted(_PROVIDER_ENV_VARS))
            raise RuntimeError(f"Unknown LLM provider '{provider}'. Valid providers: {valid}.")
        if selected_provider not in available:
            env_var = _PROVIDER_ENV_VARS[selected_provider]
            raise RuntimeError(f"Provider '{selected_provider}' requested, but {env_var} is not set.")

    api_key = os.environ[_PROVIDER_ENV_VARS[selected_provider]].strip()
    selected_model = (model or _DEFAULT_MODELS[selected_provider]).strip()
    prompt_payload = json.dumps(spec.to_dict(), indent=2)

    if selected_provider == "openai":
        raw_text = _call_openai(prompt_payload, api_key, selected_model, timeout)
    elif selected_provider == "anthropic":
        raw_text = _call_anthropic(prompt_payload, api_key, selected_model, timeout)
    else:
        raw_text = _call_gemini(prompt_payload, api_key, selected_model, timeout)

    updates = _extract_json_object(raw_text)
    return _merge_spec(spec, updates)
