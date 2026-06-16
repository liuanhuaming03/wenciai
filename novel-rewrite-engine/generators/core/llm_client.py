from __future__ import annotations

import os
import json
import subprocess
import time
from typing import Any

import requests

DEFAULT_ARK_BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"
DEFAULT_PACKY_BASE_URL = "https://www.packyapi.com/v1"
DEFAULT_MODEL_IDS = {
    "deepseek": "deepseek-v3-2-251201",
    "deepseek-v4": "deepseek-v4",
    "doubao": "doubao-seed-character-251128",
    "kimi": "",
    "gemini": "gemini-3-pro-preview",
    "claude": "claude-sonnet-4-5",
    "gpt5.4": "gpt-5.4",
}


def build_volc_model_cfg(keys_config: dict) -> dict:
    """Build Volcengine ARK model config for multiple logical model aliases."""

    def pick(env_names: list[str], raw: dict, key: str, fallback: str = "") -> str:
        for env_name in env_names:
            value = os.getenv(env_name, "").strip()
            if value:
                return value
        value = str(raw.get(key, "") or "").strip()
        if value:
            return value
        return fallback

    source = keys_config if isinstance(keys_config, dict) else {}
    legacy_volc = source.get("volc", {}) if isinstance(source.get("volc", {}), dict) else {}

    def build_alias(
        alias: str,
        *,
        env_prefix: str,
        base_fallback: str = DEFAULT_ARK_BASE_URL,
        api_style: str = "responses",
        extra_api_key_envs: list[str] | None = None,
        extra_base_url_envs: list[str] | None = None,
        extra_model_id_envs: list[str] | None = None,
    ) -> dict:
        raw = source.get(alias, {}) if isinstance(source.get(alias, {}), dict) else {}
        fallback_raw = legacy_volc if alias == "deepseek" else {}
        merged = {**fallback_raw, **raw}
        raw_api_style = str(merged.get("api_style", "") or "").strip()
        return {
            "api_key": pick(
                [f"{env_prefix}_API_KEY", *(extra_api_key_envs or []), "VOLC_API_KEY", "ARK_API_KEY"],
                merged,
                "api_key",
            ),
            "base_url": pick(
                [f"{env_prefix}_BASE_URL", *(extra_base_url_envs or []), "VOLC_BASE_URL", "ARK_BASE_URL"],
                merged,
                "base_url",
                base_fallback,
            ),
            "model_id": pick(
                (
                    [f"{env_prefix}_MODEL_ID", *(extra_model_id_envs or []), "VOLC_MODEL_ID", "ARK_MODEL_ID"]
                    if alias == "deepseek"
                    else [f"{env_prefix}_MODEL_ID", *(extra_model_id_envs or [])]
                ),
                merged,
                "model_id",
                DEFAULT_MODEL_IDS.get(alias, ""),
            ),
            "api_style": raw_api_style or api_style,
        }

    cfg = {
        "deepseek": build_alias("deepseek", env_prefix="DEEPSEEK"),
        "doubao": build_alias("doubao", env_prefix="DOUBAO", api_style="openai_chat"),
        "kimi": build_alias("kimi", env_prefix="KIMI"),
        "deepseek-v4": build_alias(
            "deepseek-v4",
            env_prefix="DEEPSEEK_V4",
            base_fallback=DEFAULT_PACKY_BASE_URL,
            api_style="openai_chat",
            extra_api_key_envs=["PACKY_API_KEY"],
            extra_base_url_envs=["PACKY_BASE_URL"],
            extra_model_id_envs=["PACKY_DEEPSEEK_V4_MODEL_ID"],
        ),
        "gemini": build_alias(
            "gemini",
            env_prefix="GEMINI",
            base_fallback=DEFAULT_PACKY_BASE_URL,
            api_style="openai_chat",
            extra_api_key_envs=["PACKY_API_KEY"],
            extra_base_url_envs=["PACKY_BASE_URL"],
            extra_model_id_envs=["PACKY_GEMINI_MODEL_ID"],
        ),
        "claude": build_alias(
            "claude",
            env_prefix="CLAUDE",
            base_fallback=DEFAULT_PACKY_BASE_URL,
            api_style="openai_chat",
            extra_api_key_envs=["PACKY_API_KEY", "ANTHROPIC_API_KEY"],
            extra_base_url_envs=["PACKY_BASE_URL"],
            extra_model_id_envs=["PACKY_CLAUDE_MODEL_ID"],
        ),
        "gpt5.4": build_alias(
            "gpt5.4",
            env_prefix="GPT5_4",
            base_fallback=DEFAULT_PACKY_BASE_URL,
            api_style="openai_chat",
            extra_api_key_envs=["PACKY_API_KEY", "GPT54_API_KEY", "OPENAI_API_KEY"],
            extra_base_url_envs=["PACKY_BASE_URL", "OPENAI_BASE_URL"],
            extra_model_id_envs=["PACKY_GPT5_4_MODEL_ID", "GPT54_MODEL_ID"],
        ),
    }
    if not str(cfg["doubao"].get("api_key") or "").strip() and str(cfg["deepseek"].get("api_key") or "").strip():
        cfg["doubao"]["api_key"] = cfg["deepseek"].get("api_key", "")
        cfg["doubao"]["base_url"] = cfg["doubao"].get("base_url") or cfg["deepseek"].get("base_url", DEFAULT_ARK_BASE_URL)
    cfg["volc"] = dict(cfg["deepseek"])
    return cfg


def _resolve_chat_completions_url(base_url: str) -> str:
    cleaned = str(base_url or "").rstrip("/")
    if cleaned.lower().endswith("/chat/completions"):
        return cleaned
    return f"{cleaned}/chat/completions"


def _extract_chat_message_content(data: dict) -> str:
    choice = (data.get("choices") or [{}])[0]
    message = choice.get("message") or {}
    content = message.get("content", "")
    if isinstance(content, str):
        text = content.strip()
        if text:
            return text
        return str(message.get("reasoning_content", "") or choice.get("reasoning_content", "") or "").strip()
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                text = item.get("text") or item.get("content") or ""
                if text:
                    parts.append(str(text))
        return "".join(parts).strip()
    return str(content or "").strip()


def _post_json_with_curl(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: int) -> dict[str, Any]:
    args = [
        "curl",
        "-sS",
        "--fail-with-body",
        "--max-time",
        str(int(timeout)),
        url,
    ]
    for key, value in headers.items():
        args.extend(["-H", f"{key}: {value}"])
    args.extend(["-d", json.dumps(payload, ensure_ascii=False)])
    result = subprocess.run(args, text=True, capture_output=True, check=False)
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout or f"curl exited {result.returncode}").strip())
    return json.loads(result.stdout)


def call_responses_api(
    *,
    model_config: dict,
    model_name: str,
    default_model: str,
    retry_times: int,
    retry_sleep: int,
    system: str,
    user: str,
    max_tokens: int = 1600,
    temperature: float = 0.85,
    timeout: int = 120,
) -> str:
    """Call the configured model endpoint and return text."""
    selected_model = str(model_name or default_model or "").strip() or default_model
    conf: dict[str, Any] = model_config.get(selected_model, {}) if isinstance(model_config, dict) else {}
    if not conf and selected_model == "volc":
        conf = model_config.get("deepseek", {})
    if not conf:
        raise RuntimeError(f"[{selected_model}] 未找到模型配置")
    api_key = str(conf.get("api_key", "") or "").strip()
    if not api_key:
        raise RuntimeError(f"[{selected_model}] API Key 未配置")
    model_id = str(conf.get("model_id", "") or "").strip()
    if not model_id:
        raise RuntimeError(f"[{selected_model}] model_id 未配置。请在 config/secrets/model_api_keys.json 中填写该模型的 model_id。")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (compatible; novel-rewrite-engine/1.0)",
    }
    base_url = str(conf["base_url"]).rstrip("/")
    api_style = str(conf.get("api_style", "") or "").strip().lower()
    if api_style in {"responses", "openai_responses"}:
        use_chat = False
    elif api_style in {"openai_chat", "chat_completions", "chat"}:
        use_chat = True
    else:
        use_chat = "/v1" in base_url or "packyapi.com" in base_url
    if use_chat:
        url = _resolve_chat_completions_url(base_url)
        messages = [
            {"role": "system", "content": system or ""},
            {"role": "user", "content": user or ""},
        ]
        if "claude" in selected_model.lower() or "claude" in model_id.lower():
            messages = [{"role": "user", "content": f"{system or ''}\n\n{user or ''}".strip()}]
        payload = {
            "model": model_id,
            "stream": False,
            "temperature": temperature,
            "max_tokens": int(max_tokens),
            "messages": messages,
        }
    else:
        url = base_url + "/responses"
        payload = {
            "model": model_id,
            "stream": False,
            "temperature": temperature,
            "max_output_tokens": int(max_tokens),
            "input": [
                {
                    "role": "user",
                    "content": [{"type": "input_text", "text": f"{system}\n\n{user}"}],
                }
            ],
        }

    last_err: Exception | None = None
    for attempt in range(1, int(retry_times) + 1):
        try:
            try:
                response = requests.post(url, headers=headers, json=payload, timeout=timeout)
                response.raise_for_status()
                data = response.json()
            except requests.exceptions.RequestException:
                if "packyapi.com" not in url:
                    raise
                data = _post_json_with_curl(url, headers, payload, timeout)
            if use_chat:
                text = _extract_chat_message_content(data)
                if text:
                    return text
                raise RuntimeError(f"[{selected_model}] chat/completions 返回为空")
            return data["output"][0]["content"][0]["text"].strip()
        except Exception as exc:
            last_err = exc
            if attempt < int(retry_times):
                print(f"\n  【重试{attempt}】{exc}")
                time.sleep(int(retry_sleep) * attempt)
    raise last_err if last_err is not None else RuntimeError("模型调用失败")
