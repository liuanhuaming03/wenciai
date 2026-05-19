from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from collections import deque
from pathlib import Path
from typing import Callable

PROJECT_ROOT = Path(__file__).resolve().parents[3]
ENGINE_ROOT = PROJECT_ROOT / "novel-rewrite-engine"
ENGINE_ENTRY = ENGINE_ROOT / "scripts" / "backend_generate.py"
RAW_LOG_LIMIT = 40


def count_chars(text: str) -> int:
    raw = str(text or "")
    return len("".join(raw.split()))


def _pick_python() -> str:
    for candidate in ("python3.13",):
        path = shutil.which(candidate)
        if path:
            return path
    return sys.executable


def _build_env() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    # 统一由当前项目配置驱动第三环节，避免宿主机全局 DEEPSEEK_* 环境变量覆盖本地引擎配置。
    for key in (
        "DEEPSEEK_API_KEY",
        "DEEPSEEK_BASE_URL",
        "DEEPSEEK_MODEL_ID",
        "DOUBAO_API_KEY",
        "DOUBAO_BASE_URL",
        "DOUBAO_MODEL_ID",
        "KIMI_API_KEY",
        "KIMI_BASE_URL",
        "KIMI_MODEL_ID",
        "ARK_API_KEY",
        "ARK_BASE_URL",
        "ARK_MODEL_ID",
    ):
        env.pop(key, None)
    env["VOLC_API_KEY"] = env.get("VOLC_API_KEY") or env.get("VOLCENGINE_API_KEY", "")
    env["VOLC_BASE_URL"] = env.get("VOLC_BASE_URL") or env.get("VOLCENGINE_BASE_URL", "")
    env["VOLC_MODEL_ID"] = env.get("VOLC_MODEL_ID") or env.get("VOLCENGINE_MODEL", "deepseek-v3-2-251201")
    # 强制离线加载模型，避免 HuggingFace SSL 超时导致 RAG 静默失败
    env["HF_HUB_OFFLINE"] = "1"
    return env


def _format_engine_failure(error_message: str, code: int, raw_logs: deque[str]) -> str:
    base = error_message.strip() or f"第三部分引擎执行失败，退出码: {code}"
    if not raw_logs:
        return base
    log_block = "\n".join(raw_logs).strip()
    if not log_block:
        return base
    return f"{base}\n--- 第三部分最后输出 ---\n{log_block}"


def generate_novel(
    *,
    outline: str,
    title: str,
    model: str = "volc",
    input_filename: str | None = None,
    enable_polish: bool = True,
    progress_callback: Callable[[dict], None] | None = None,
    extra_requirement: str = "",
    humanized: bool = False,
    save_blueprint: bool = True,
    intro_text: str = "",
    source_text: str = "",
) -> str:
    if not ENGINE_ENTRY.exists():
        raise RuntimeError(f"第三部分引擎入口不存在: {ENGINE_ENTRY}")

    payload = {
        "outline": outline,
        "title": title,
        "model": model or "volc",
        "input_filename": input_filename or title,
        "enable_polish": bool(enable_polish),
        "extra_requirement": extra_requirement,
        "humanized": bool(humanized),
        "save_blueprint": bool(save_blueprint),
        "intro_text": str(intro_text or "").strip(),
        "source_text": str(source_text or "").strip(),
    }

    proc = subprocess.Popen(
        [_pick_python(), str(ENGINE_ENTRY)],
        cwd=str(ENGINE_ROOT),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_build_env(),
        bufsize=1,
    )

    assert proc.stdin is not None
    proc.stdin.write(json.dumps(payload, ensure_ascii=False))
    proc.stdin.close()

    result_payload: dict = {}
    error_message = ""
    raw_logs: deque[str] = deque(maxlen=RAW_LOG_LIMIT)

    assert proc.stdout is not None
    for line in proc.stdout:
        text = line.strip()
        if not text:
            continue
        try:
            event = json.loads(text)
        except Exception:
            raw_logs.append(text)
            continue
        event_type = str(event.get("type") or "").strip()
        data = event.get("payload") or {}
        if event_type == "progress" and progress_callback:
            progress_callback(data)
        elif event_type == "result":
            result_payload = data if isinstance(data, dict) else {}
        elif event_type == "error":
            error_message = str((data or {}).get("message") or "第三部分引擎执行失败")
            raw_logs.append(f"[error-event] {error_message}")

    code = proc.wait()
    if code != 0:
        raise RuntimeError(_format_engine_failure(error_message, code, raw_logs))

    output_path = str(result_payload.get("output_path") or "").strip()
    if not output_path:
        raise RuntimeError(_format_engine_failure("第三部分引擎未返回输出路径", code, raw_logs))
    return output_path


def regenerate_chapter(
    *,
    outline: str,
    title: str,
    blueprint: dict,
    plan: list[dict],
    chapter_no: int,
    previous_summary: dict | None = None,
    existing_chapters: list[str] | None = None,
    model: str = "volc",
    enable_polish: bool = True,
    progress_callback: Callable[[dict], None] | None = None,
    extra_requirement: str = "",
    humanized: bool = False,
) -> dict:
    payload = {
        "mode": "regenerate_chapter",
        "outline": outline,
        "title": title,
        "model": model or "volc",
        "enable_polish": bool(enable_polish),
        "extra_requirement": extra_requirement,
        "humanized": bool(humanized),
        "blueprint": blueprint or {},
        "plan": plan or [],
        "chapter_no": int(chapter_no),
        "previous_summary": previous_summary or {},
        "existing_chapters": existing_chapters or [],
    }

    proc = subprocess.Popen(
        [_pick_python(), str(ENGINE_ENTRY)],
        cwd=str(ENGINE_ROOT),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_build_env(),
        bufsize=1,
    )

    assert proc.stdin is not None
    proc.stdin.write(json.dumps(payload, ensure_ascii=False))
    proc.stdin.close()

    result_payload: dict = {}
    error_message = ""
    raw_logs: deque[str] = deque(maxlen=RAW_LOG_LIMIT)

    assert proc.stdout is not None
    for line in proc.stdout:
        text = line.strip()
        if not text:
            continue
        try:
            event = json.loads(text)
        except Exception:
            raw_logs.append(text)
            continue
        event_type = str(event.get("type") or "").strip()
        data = event.get("payload") or {}
        if event_type == "progress" and progress_callback:
            progress_callback(data)
        elif event_type == "result":
            result_payload = data if isinstance(data, dict) else {}
        elif event_type == "error":
            error_message = str((data or {}).get("message") or "第三部分章节重生成失败")
            raw_logs.append(f"[error-event] {error_message}")

    code = proc.wait()
    if code != 0:
        raise RuntimeError(_format_engine_failure(error_message, code, raw_logs))
    if not result_payload:
        raise RuntimeError(_format_engine_failure("第三部分章节重生成未返回结果", code, raw_logs))
    return result_payload
