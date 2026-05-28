#!/usr/bin/env python3
"""LLM-assisted chunk route labeler for the simplified RAG schema.

The labeler owns only snippet_routes. Everything else used by retrieval is
either real source text, source metadata, or chapter-card fields written by the
builder.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import requests

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.append(str(PROJECT_ROOT))

from generators.core.config_paths import resolve_config_path

MODEL_KEYS_PATH = resolve_config_path("model_api_keys")
SCHEMA_PATH = resolve_config_path("chunk_label_schema")
PROMPT_PATH = resolve_config_path("chunk_label_prompt")
CACHE_DIR = PROJECT_ROOT / "outputs" / "chunk_label_cache"

VALID_ROUTES = {"dialogue", "action", "emotion", "conflict", "progression", "hook"}

ACTION_HINTS = ("抓", "推", "甩", "按", "拽", "扯", "递", "拿出", "掏出", "拨", "挂断", "截图", "签字", "转身", "离开")
EMOTION_HINTS = ("冷笑", "讽刺", "委屈", "愤怒", "慌", "怕", "怔", "沉默", "哽咽", "眼眶", "发白", "难堪")
CONFLICT_HINTS = ("离婚", "退婚", "凭什么", "质问", "背叛", "出轨", "小三", "怀孕", "羞辱", "告状", "反驳", "证据", "揭穿")
HOOK_HINTS = ("电话响", "来电", "消息", "门口", "下一秒", "突然", "我等的", "事情还没完", "屏幕", "照片")


def _load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


MODEL_CFG = _load_json(MODEL_KEYS_PATH)
SCHEMA_TEXT = json.dumps(_load_json(SCHEMA_PATH), ensure_ascii=False, indent=2)
PROMPT_TEMPLATE = PROMPT_PATH.read_text(encoding="utf-8").strip() if PROMPT_PATH.exists() else ""
SCHEMA_SIGNATURE = hashlib.sha1((SCHEMA_TEXT + "\n" + PROMPT_TEMPLATE).encode("utf-8")).hexdigest()[:16]


def _pick_model_config(model_name: str = "volc") -> dict[str, str]:
    alias = str(model_name or "deepseek").strip().lower() or "deepseek"
    if alias == "volc":
        alias = "deepseek"
    raw = MODEL_CFG.get(alias, {}) if isinstance(MODEL_CFG, dict) else {}
    if not isinstance(raw, dict):
        raw = {}
    env_prefix = alias.upper()
    return {
        "api_key": (
            os.getenv(f"{env_prefix}_API_KEY", "").strip()
            or os.getenv("VOLC_API_KEY", "").strip()
            or os.getenv("ARK_API_KEY", "").strip()
            or str(raw.get("api_key", "")).strip()
        ),
        "base_url": (
            os.getenv(f"{env_prefix}_BASE_URL", "").strip()
            or os.getenv("VOLC_BASE_URL", "").strip()
            or os.getenv("ARK_BASE_URL", "").strip()
            or str(raw.get("base_url", "")).strip()
            or "https://ark.cn-beijing.volces.com/api/v3"
        ),
        "model_id": (
            os.getenv(f"{env_prefix}_MODEL_ID", "").strip()
            or os.getenv("VOLC_MODEL_ID", "").strip()
            or os.getenv("ARK_MODEL_ID", "").strip()
            or str(raw.get("model_id", "")).strip()
        ),
    }


def _llm_call(system_prompt: str, user_prompt: str, model_name: str = "volc", max_tokens: int = 2200, temperature: float = 0.1) -> str:
    conf = _pick_model_config(model_name)
    api_key, base_url, model_id = conf.get("api_key", ""), conf.get("base_url", ""), conf.get("model_id", "")
    if not api_key or not base_url or not model_id:
        raise RuntimeError(f"模型配置不完整：{model_name}")
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    is_responses = "volces.com" in base_url
    if is_responses:
        url = base_url.rstrip("/") + "/responses"
        payload: dict[str, Any] = {
            "model": model_id,
            "temperature": temperature,
            "max_output_tokens": int(max_tokens),
            "stream": False,
            "input": [{"role": "user", "content": [{"type": "input_text", "text": f"{system_prompt}\n\n{user_prompt}"}]}],
        }
    else:
        url = base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": model_id,
            "temperature": temperature,
            "max_tokens": int(max_tokens),
            "stream": False,
            "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
        }
    last_error: Exception | None = None
    for attempt in range(1, 4):
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=180)
            resp.raise_for_status()
            data = resp.json()
            if is_responses:
                return str(data["output"][0]["content"][0]["text"]).strip()
            return str(data["choices"][0]["message"]["content"]).strip()
        except Exception as exc:
            last_error = exc
            if attempt < 3:
                time.sleep(attempt)
    raise RuntimeError(f"LLM 标注请求失败：{last_error}") from last_error


def _parse_json_block(raw_text: str) -> dict:
    text = str(raw_text or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        text = text[start:end + 1]
    return json.loads(text)


def _stable_hash(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _infer_routes(text: str, *, is_paywall_candidate: bool = False) -> list[str]:
    t = str(text or "")
    routes: list[str] = []

    def add(route: str) -> None:
        if route in VALID_ROUTES and route not in routes:
            routes.append(route)

    if "“" in t or "”" in t or "？" in t or "!" in t or "！" in t:
        add("dialogue")
    if any(hint in t for hint in ACTION_HINTS):
        add("action")
    if any(hint in t for hint in EMOTION_HINTS):
        add("emotion")
    if any(hint in t for hint in CONFLICT_HINTS):
        add("conflict")
    if any(hint in t for hint in HOOK_HINTS) or is_paywall_candidate:
        add("hook")
    add("progression")
    return routes[:4]


def _fallback_label(chunk: dict[str, Any]) -> dict[str, Any]:
    text = str(chunk.get("text", "") or "")
    routes = _infer_routes(text, is_paywall_candidate=bool(chunk.get("is_paywall_candidate")))
    return {
        "snippet_routes": routes,
        "label_source": "fallback_rule",
    }


def _sanitize_label(item: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
    routes = item.get("snippet_routes", [])
    if isinstance(routes, str):
        routes = re.split(r"[|｜,，、/\s]+", routes)
    clean_routes: list[str] = []
    for route in routes or []:
        route = str(route or "").strip()
        if route == "setting":
            continue
        if route in VALID_ROUTES and route not in clean_routes:
            clean_routes.append(route)
    if not clean_routes:
        clean_routes = list(fallback["snippet_routes"])
    return {
        "snippet_routes": clean_routes[:4],
        "label_source": "llm",
    }


def _cache_path(payload_hash: str) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR / f"{SCHEMA_SIGNATURE}_{payload_hash}.json"


def _build_user_prompt(source_name: str, title: str, section_type: str, chapter_no: str, section_text: str, scene_chunks: list[dict]) -> str:
    chunks = [
        {
            "chunk_id": str(chunk.get("chunk_id", "")),
            "content_role": str(chunk.get("content_role", "")),
            "is_paywall_candidate": bool(chunk.get("is_paywall_candidate")),
            "text": str(chunk.get("text", "") or "")[:900],
        }
        for chunk in scene_chunks
    ]
    payload = {
        "source": source_name,
        "title": title,
        "section_type": section_type,
        "chapter_no": chapter_no,
        "section_excerpt": str(section_text or "")[:1200],
        "allowed_snippet_routes": sorted(VALID_ROUTES),
        "chunks": chunks,
        "schema": _load_json(SCHEMA_PATH),
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def label_scene_chunks(
    *,
    source_name: str,
    title: str,
    section_type: str,
    chapter_no: str,
    section_text: str,
    scene_chunks: list[dict],
    model_name: str = "volc",
) -> dict[str, dict[str, Any]]:
    if not scene_chunks:
        return {}

    fallback_map = {str(chunk.get("chunk_id", "")): _fallback_label(chunk) for chunk in scene_chunks}
    use_llm = str(os.getenv("CHUNK_LABEL_USE_LLM", "0")).strip().lower() in {"1", "true", "yes", "on"}
    if not use_llm:
        return fallback_map
    payload_hash = _stable_hash({
        "source": source_name,
        "section_type": section_type,
        "chapter_no": chapter_no,
        "chunks": [
            {
                "id": str(chunk.get("chunk_id", "")),
                "text": str(chunk.get("text", "") or "")[:900],
                "role": str(chunk.get("content_role", "")),
            }
            for chunk in scene_chunks
        ],
    })
    cache_path = _cache_path(payload_hash)
    if cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(cached, dict):
                return cached
        except Exception:
            pass

    system_prompt = PROMPT_TEMPLATE or "你是短篇小说 RAG chunk 极简标签标注器，只输出合法 JSON。"
    user_prompt = _build_user_prompt(source_name, title, section_type, chapter_no, section_text, scene_chunks)
    try:
        raw = _llm_call(system_prompt, user_prompt, model_name=model_name)
        parsed = _parse_json_block(raw)
        labels = parsed.get("labels", []) if isinstance(parsed, dict) else []
    except Exception:
        labels = []

    result: dict[str, dict[str, Any]] = {}
    used = set()
    for item in labels:
        if not isinstance(item, dict):
            continue
        chunk_id = str(item.get("chunk_id", "") or "").strip()
        if not chunk_id or chunk_id not in fallback_map or chunk_id in used:
            continue
        result[chunk_id] = _sanitize_label(item, fallback_map[chunk_id])
        used.add(chunk_id)
    for chunk_id, fallback in fallback_map.items():
        if chunk_id not in result:
            result[chunk_id] = fallback

    try:
        cache_path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass
    return result
