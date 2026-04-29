from __future__ import annotations

import os
import time
from typing import Any

import requests


def build_volc_model_cfg(keys_config: dict) -> dict:
    """Build the single supported Volcengine ARK DeepSeek model config."""

    def pick(env_names: list[str], key: str, fallback: str = "") -> str:
        for env_name in env_names:
            value = os.getenv(env_name, "").strip()
            if value:
                return value
        raw = keys_config.get("volc", {}) if isinstance(keys_config, dict) else {}
        if isinstance(raw, dict):
            value = str(raw.get(key, "") or "").strip()
            if value:
                return value
        return fallback

    return {
        "volc": {
            "api_key": pick(["VOLC_API_KEY", "VOLCENGINE_API_KEY", "ARK_API_KEY"], "api_key"),
            "base_url": pick(
                ["VOLC_BASE_URL", "VOLCENGINE_BASE_URL", "ARK_BASE_URL"],
                "base_url",
                "https://ark.cn-beijing.volces.com/api/v3",
            ),
            "model_id": pick(
                ["VOLC_MODEL_ID", "VOLCENGINE_MODEL", "ARK_MODEL_ID"],
                "model_id",
                "deepseek-v3-2-251201",
            ),
        }
    }


def call_responses_api(
    *,
    model_config: dict,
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
    conf: dict[str, Any] = model_config.get(default_model, {}) if isinstance(model_config, dict) else {}
    api_key = str(conf.get("api_key", "") or "").strip()
    if not api_key:
        raise RuntimeError(f"[{default_model}] API Key 未配置")

    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    url = str(conf["base_url"]).rstrip("/") + "/responses"
    payload = {
        "model": conf["model_id"],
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
