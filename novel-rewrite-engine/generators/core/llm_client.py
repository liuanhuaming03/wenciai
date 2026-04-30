from __future__ import annotations

import os
import time
from typing import Any

import requests

DEFAULT_ARK_BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"
DEFAULT_MODEL_IDS = {
    "deepseek": "deepseek-v3-2-251201",
    "doubao": "",
    "kimi": "",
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

    def build_alias(alias: str, *, env_prefix: str) -> dict:
        raw = source.get(alias, {}) if isinstance(source.get(alias, {}), dict) else {}
        fallback_raw = legacy_volc if alias == "deepseek" else {}
        merged = {**fallback_raw, **raw}
        return {
            "api_key": pick(
                [f"{env_prefix}_API_KEY", "VOLC_API_KEY", "ARK_API_KEY"],
                merged,
                "api_key",
            ),
            "base_url": pick(
                [f"{env_prefix}_BASE_URL", "VOLC_BASE_URL", "ARK_BASE_URL"],
                merged,
                "base_url",
                DEFAULT_ARK_BASE_URL,
            ),
            "model_id": pick(
                [f"{env_prefix}_MODEL_ID", "VOLC_MODEL_ID", "ARK_MODEL_ID"] if alias == "deepseek" else [f"{env_prefix}_MODEL_ID"],
                merged,
                "model_id",
                DEFAULT_MODEL_IDS.get(alias, ""),
            ),
        }

    cfg = {
        "deepseek": build_alias("deepseek", env_prefix="DEEPSEEK"),
        "doubao": build_alias("doubao", env_prefix="DOUBAO"),
        "kimi": build_alias("kimi", env_prefix="KIMI"),
    }
    cfg["volc"] = dict(cfg["deepseek"])
    return cfg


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
    """Call Volcengine/OpenAI-compatible Responses API and return text."""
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
        raise RuntimeError(f"[{selected_model}] model_id 未配置。请在 config/model_api_keys.json 中填写该模型在火山方舟的接入点 model_id。")

    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    url = str(conf["base_url"]).rstrip("/") + "/responses"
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
            response = requests.post(url, headers=headers, json=payload, timeout=timeout)
            response.raise_for_status()
            data = response.json()
            return data["output"][0]["content"][0]["text"].strip()
        except Exception as exc:
            last_err = exc
            if attempt < int(retry_times):
                print(f"\n  【重试{attempt}】{exc}")
                time.sleep(int(retry_sleep) * attempt)
    raise last_err if last_err is not None else RuntimeError("模型调用失败")
