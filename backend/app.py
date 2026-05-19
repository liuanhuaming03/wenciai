"""
文辞AI 后端 - 纯 API 服务（前后端分离版）

三大模块合并：
  - services/splitter   — 小说拆解
  - services/adapter    — 改编框架生成（LLM + 核心梗匹配）
  - services/writer     — 内容生成（逐章写作）
"""

import json
import os
import re
import sys
import threading
import time
import uuid
from copy import deepcopy
from datetime import timedelta
from pathlib import Path

import requests as http_requests
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

# 加载根目录 .env 文件（兼容 backend/ 和 wenciai/ 两种启动方式）
for env_path in [BASE_DIR.parent / ".env", BASE_DIR / ".env"]:
    if env_path.exists():
        load_dotenv(env_path, override=True)
        break
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from flask import Flask, jsonify, redirect, request, send_from_directory, session
from flask_cors import CORS

from routes.history_reference import init_history_reference_routes
from services.adapter.llm_extractor import LLMExtractor
from services.intro_editor import editor as intro_editor
from services.workflow_state import (
    FileWorkflowStateRepository,
    Step1DraftService,
    Step2DraftService,
    Step3DraftService,
    Step4DraftService,
    TaskService,
)

app = Flask(__name__, static_folder=None, template_folder=None)
CORS(app, resources={r"/api/*": {"origins": "*"}, r"/auth/*": {"origins": "*"}}, supports_credentials=True)

# ========================================
# OAuth 2.0 看板单点登录配置
# ========================================
app.secret_key = os.getenv("FLASK_SECRET_KEY", "wenciai-dev-secret-key-change-in-production")
app.permanent_session_lifetime = timedelta(minutes=120)

KANBAN_BASE_URL = os.getenv("KANBAN_BASE_URL", "https://manager.tianzhi8888.com")
KANBAN_CLIENT_ID = os.getenv("KANBAN_CLIENT_ID", "wenci")
KANBAN_CLIENT_SECRET = os.getenv("KANBAN_CLIENT_SECRET", "AE9B82B813A98862200998638D98524C")
KANBAN_REDIRECT_URI = os.getenv("KANBAN_REDIRECT_URI", "http://124.174.31.51/auth/callback")

# 是否启用看板 OAuth 登录（开发环境可设为 false 跳过）
OAUTH_ENABLED = os.getenv("OAUTH_ENABLED", "true").lower() in ("true", "1", "yes")

# 火山引擎 ARK API 配置（默认）
VOLCENGINE_API_KEY = os.getenv("VOLCENGINE_API_KEY", "65b936d0-321e-4e2c-ae07-56bf76586734")
VOLCENGINE_BASE_URL = os.getenv("VOLCENGINE_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3")

PROJECT_ROOT = BASE_DIR.parent
ANALYSIS_FILE = BASE_DIR / "output" / "novel_environment_output" / "novel_analysis_merged.json"
WORLDVIEW_OPTIONS = ["现代", "年代", "古代", "未来", "玄幻"]
HISTORY_REFERENCE_RUNS_DIR = PROJECT_ROOT / "novel-splitter" / "runs"
REWRITE_ENGINE_DIR = PROJECT_ROOT / "novel-rewrite-engine"
RAG_REFERENCE_DIR = REWRITE_ENGINE_DIR / "data" / "output" / "generated_novels" / "references"
RAG_EXPORT_DIR = REWRITE_ENGINE_DIR / "outputs" / "rag_exports"
WORKFLOW_STATE_DATA_DIR = BASE_DIR / "output" / "workflow_state"
FRONTEND_DIR = PROJECT_ROOT / "frontend"

# 模块路径（合并后使用本地包）
SPLITTER_HOOK_TAGS_PATH = BASE_DIR / "services" / "splitter" / "hook_tags.json"

# 快照保存目录
SNAPSHOT_DIR = BASE_DIR / "tests" / "snapshots"
SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
WRITE_JOB_OUTPUT_DIR = BASE_DIR / "output" / "write_jobs"
WRITE_JOB_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# 初始化 LLM 提取器（默认使用火山引擎 ARK）
extractor = LLMExtractor()
_SPLITTER_MODULE = None
_WRITER_MODULE = None
WRITE_JOBS = {}
WRITE_JOBS_LOCK = threading.Lock()
RAG_LIBRARY_CACHE = {}
RAG_LIBRARY_CACHE_LOCK = threading.Lock()

init_history_reference_routes(app, runs_dir=HISTORY_REFERENCE_RUNS_DIR)


@app.route("/", methods=["GET"])
@app.route("/index.html", methods=["GET"])
def index_page():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/css/<path:filename>", methods=["GET"])
def frontend_css(filename: str):
    return send_from_directory(FRONTEND_DIR / "css", filename)


@app.route("/js/<path:filename>", methods=["GET"])
def frontend_js(filename: str):
    return send_from_directory(FRONTEND_DIR / "js", filename)


@app.route("/assets/<path:filename>", methods=["GET"])
def frontend_assets(filename: str):
    return send_from_directory(FRONTEND_DIR / "assets", filename)


@app.route("/rag-debug", methods=["GET"])
def rag_debug_page():
    return send_from_directory(PROJECT_ROOT / "frontend", "rag_debug.html")


@app.route("/rag-library", methods=["GET"])
def rag_library_page():
    return send_from_directory(PROJECT_ROOT / "frontend", "rag_library.html")


@app.route("/api/rag_debug/references", methods=["GET"])
def rag_debug_references():
    files = []
    if RAG_REFERENCE_DIR.exists():
        for path in sorted(RAG_REFERENCE_DIR.glob("*_references.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            files.append({
                "name": path.name,
                "path": str(path),
                "mtime": path.stat().st_mtime,
                "size": path.stat().st_size,
            })
    return jsonify({"references": files})


@app.route("/api/rag_debug/reference", methods=["GET"])
def rag_debug_reference():
    name = (request.args.get("name") or "").strip()
    if not name:
        return bad_request("缺少参考文件名")
    path = (RAG_REFERENCE_DIR / name).resolve()
    if RAG_REFERENCE_DIR.resolve() not in path.parents or not path.exists() or path.suffix != ".json":
        return jsonify({"error": "参考文件不存在"}), 404
    try:
        return jsonify(json.loads(path.read_text(encoding="utf-8")))
    except Exception as exc:
        return jsonify({"error": f"参考文件读取失败: {exc}"}), 500


def _rag_export_path(name: str) -> Path:
    return RAG_EXPORT_DIR / name


def _read_rag_export_json(name: str):
    path = _rag_export_path(name)
    if not path.exists():
        raise FileNotFoundError(str(path))
    stat = path.stat()
    cache_key = str(path.resolve())
    with RAG_LIBRARY_CACHE_LOCK:
        cached = RAG_LIBRARY_CACHE.get(cache_key)
        if cached and cached.get("mtime") == stat.st_mtime and cached.get("size") == stat.st_size:
            return cached["data"]
        data = json.loads(path.read_text(encoding="utf-8"))
        RAG_LIBRARY_CACHE[cache_key] = {"mtime": stat.st_mtime, "size": stat.st_size, "data": data}
        return data


def _safe_text(value, max_chars: int = 0) -> str:
    if value is None:
        text = ""
    elif isinstance(value, str):
        text = value
    else:
        text = str(value)
    return text[:max_chars] if max_chars and len(text) > max_chars else text


def _record_meta(record: dict) -> dict:
    return record.get("metadata") if isinstance(record.get("metadata"), dict) else {}


def _book_id(record: dict) -> str:
    meta = _record_meta(record)
    return _safe_text(meta.get("book_id") or meta.get("source") or meta.get("title") or "unknown")


def _chapter_no(record: dict):
    meta = _record_meta(record)
    value = meta.get("chapter_no")
    try:
        return int(value)
    except (TypeError, ValueError):
        return value if value not in (None, "") else "未分章"


def _inc(counter: dict, key):
    key = _safe_text(key or "空")
    counter[key] = counter.get(key, 0) + 1


def _top_items(counter: dict, limit: int = 80) -> list[dict]:
    return [{"label": k, "count": v} for k, v in sorted(counter.items(), key=lambda item: item[1], reverse=True)[:limit]]


def _distribution(records: list[dict], meta_key: str, limit: int = 80) -> list[dict]:
    counter = {}
    for record in records:
        _inc(counter, _record_meta(record).get(meta_key))
    return _top_items(counter, limit)


def _chunk_order_number(value) -> int:
    text = _safe_text(value)
    if not text:
        return 999999
    patterns = [
        r"_l1_(\d+)",
        r"_s(\d+)",
        r"_ch\d+_(\d+)",
        r"(\d+)$",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            try:
                return int(match.group(1))
            except ValueError:
                continue
    return 999999


def _record_order_key(record: dict):
    meta = _record_meta(record)
    record_type = _safe_text(meta.get("record_type"))
    record_rank = {
        "outline_book": 0,
        "character_profile": 1,
        "chapter_card": 2,
        "body_chunk": 0,
        "style_snippet": 1,
    }.get(record_type, 9)
    chunk_id = meta.get("chunk_id") or record.get("id")
    parent_id = meta.get("parent_chunk_id") or chunk_id
    parent_order = _chunk_order_number(parent_id)
    own_order = _chunk_order_number(chunk_id)
    section_index = meta.get("section_index")
    try:
        section_order = int(section_index)
    except (TypeError, ValueError):
        section_order = 999999
    index = record.get("index")
    try:
        export_index = int(index)
    except (TypeError, ValueError):
        export_index = 999999
    return (parent_order, record_rank, own_order, section_order, export_index)


def _normalize_rag_record(record: dict, *, include_full_text: bool = True) -> dict:
    meta = _record_meta(record)
    document = _safe_text(record.get("document") or record.get("preview") or "")
    payload = {
        "id": record.get("id"),
        "index": record.get("index"),
        "book_id": _book_id(record),
        "chapter_no": _chapter_no(record),
        "title": _safe_text(meta.get("title")),
        "source": _safe_text(meta.get("source")),
        "preview": _safe_text(record.get("preview") or document, 360),
        "document": document if include_full_text else _safe_text(document, 800),
        "retrieval_text": _safe_text(meta.get("retrieval_text") or ""),
        "search_text": _safe_text(meta.get("_search_text") or ""),
        "metadata": meta,
    }
    return payload


def _load_rag_library():
    chunks = _read_rag_export_json("chunks_export.json")
    outlines = _read_rag_export_json("outlines_export.json")
    manifest = {}
    try:
        manifest = _read_rag_export_json("rag_workspace_manifest.json")
    except FileNotFoundError:
        manifest = {}
    return {
        "manifest": manifest,
        "chunks": chunks,
        "outlines": outlines,
        "chunk_records": chunks.get("records") or [],
        "outline_records": outlines.get("records") or [],
    }


def _book_matches(record: dict, book_id: str) -> bool:
    return _book_id(record) == book_id


def _aggregate_books(chunk_records: list[dict], outline_records: list[dict]) -> list[dict]:
    books = {}

    def ensure(record: dict) -> dict:
        meta = _record_meta(record)
        bid = _book_id(record)
        item = books.setdefault(bid, {
            "book_id": bid,
            "title": "",
            "source": "",
            "chunk_records": 0,
            "outline_records": 0,
            "body_chunks": 0,
            "style_snippets": 0,
            "chapter_cards": 0,
            "chapters": set(),
            "outline_chapters": set(),
            "snippet_types": {},
            "scene_functions": {},
            "story_phases": {},
            "label_sources": {},
        })
        if not item["title"] and meta.get("title"):
            item["title"] = _safe_text(meta.get("title"))
        if not item["source"] and meta.get("source"):
            item["source"] = _safe_text(meta.get("source"))
        return item

    for record in chunk_records:
        meta = _record_meta(record)
        item = ensure(record)
        item["chunk_records"] += 1
        ch = _chapter_no(record)
        if ch != "未分章" and ch != 0:
            item["chapters"].add(ch)
        if meta.get("record_type") == "body_chunk":
            item["body_chunks"] += 1
        if meta.get("record_type") == "style_snippet":
            item["style_snippets"] += 1
        _inc(item["snippet_types"], meta.get("snippet_type"))
        _inc(item["scene_functions"], meta.get("scene_function_tag"))
        _inc(item["story_phases"], meta.get("story_phase_tag"))
        _inc(item["label_sources"], meta.get("label_source"))

    for record in outline_records:
        meta = _record_meta(record)
        item = ensure(record)
        item["outline_records"] += 1
        ch = _chapter_no(record)
        if ch != "未分章":
            item["outline_chapters"].add(ch)
        if meta.get("record_type") == "chapter_card":
            item["chapter_cards"] += 1

    out = []
    for item in books.values():
        chapters = sorted(item["chapters"], key=lambda x: (isinstance(x, str), x))
        outline_chapters = sorted(item["outline_chapters"], key=lambda x: (isinstance(x, str), x))
        out.append({
            **{k: v for k, v in item.items() if k not in {"chapters", "outline_chapters", "snippet_types", "scene_functions", "story_phases", "label_sources"}},
            "chapters": chapters,
            "outline_chapters": outline_chapters,
            "chapter_count": len(chapters),
            "outline_chapter_count": len(outline_chapters),
            "snippet_types": _top_items(item["snippet_types"], 20),
            "scene_functions": _top_items(item["scene_functions"], 20),
            "story_phases": _top_items(item["story_phases"], 20),
            "label_sources": _top_items(item["label_sources"], 20),
        })
    return sorted(out, key=lambda x: (x["source"] or x["title"] or x["book_id"]))


def _chapter_group(records: list[dict]) -> list[dict]:
    groups = {}
    for record in sorted(records, key=_record_order_key):
        ch = _chapter_no(record)
        group = groups.setdefault(ch, {"chapter_no": ch, "records": [], "stats": {}})
        group["records"].append(_normalize_rag_record(record))
    out = []
    for ch, group in groups.items():
        raw = [r for r in records if _chapter_no(r) == ch]
        group["stats"] = {
            "record_type": _distribution(raw, "record_type", 20),
            "snippet_type": _distribution(raw, "snippet_type", 20),
            "scene_function": _distribution(raw, "scene_function_tag", 20),
            "story_phase": _distribution(raw, "story_phase_tag", 20),
        }
        out.append(group)
    return sorted(out, key=lambda x: (isinstance(x["chapter_no"], str), x["chapter_no"]))


def _book_diagnostics(chunk_records: list[dict], outline_records: list[dict]) -> dict:
    chunk_chapters = { _chapter_no(r) for r in chunk_records if _chapter_no(r) not in ("未分章", 0) }
    outline_chapters = { _chapter_no(r) for r in outline_records if _record_meta(r).get("record_type") == "chapter_card" and _chapter_no(r) != "未分章" }
    by_chapter = {}
    empty_scene = 0
    empty_phase = 0
    for record in chunk_records:
        meta = _record_meta(record)
        ch = _chapter_no(record)
        bucket = by_chapter.setdefault(ch, {"chapter_no": ch, "action": 0, "hook": 0, "emotion": 0, "dialogue": 0, "records": 0})
        bucket["records"] += 1
        snippet = meta.get("snippet_type") or ""
        if snippet in bucket:
            bucket[snippet] += 1
        if not meta.get("scene_function_tag"):
            empty_scene += 1
        if not meta.get("story_phase_tag"):
            empty_phase += 1
    low_signal = [
        item for item in by_chapter.values()
        if item["records"] and (item["action"] < 2 or item["hook"] < 1 or item["emotion"] < 2)
    ]
    return {
        "missing_outline_chapters": sorted(chunk_chapters - outline_chapters, key=lambda x: (isinstance(x, str), x)),
        "outline_without_chunks": sorted(outline_chapters - chunk_chapters, key=lambda x: (isinstance(x, str), x)),
        "empty_scene_function_records": empty_scene,
        "empty_story_phase_records": empty_phase,
        "low_signal_chapters": sorted(low_signal, key=lambda x: (isinstance(x["chapter_no"], str), x["chapter_no"])),
    }


@app.route("/api/rag_library/manifest", methods=["GET"])
def rag_library_manifest():
    try:
        lib = _load_rag_library()
        chunk_records = lib["chunk_records"]
        outline_records = lib["outline_records"]
        books = _aggregate_books(chunk_records, outline_records)
        return jsonify({
            "manifest": lib["manifest"],
            "exports": {
                "chunks": {
                    "collection": lib["chunks"].get("collection"),
                    "count": lib["chunks"].get("count") or len(chunk_records),
                    "schema_version": lib["chunks"].get("schema_version"),
                },
                "outlines": {
                    "collection": lib["outlines"].get("collection"),
                    "count": lib["outlines"].get("count") or len(outline_records),
                    "schema_version": lib["outlines"].get("schema_version"),
                },
            },
            "summary": {
                "book_count": len(books),
                "chunk_records": len(chunk_records),
                "outline_records": len(outline_records),
                "record_type": _distribution(chunk_records + outline_records, "record_type"),
                "snippet_type": _distribution(chunk_records, "snippet_type"),
                "scene_function": _distribution(chunk_records, "scene_function_tag"),
                "story_phase": _distribution(chunk_records, "story_phase_tag"),
                "label_source": _distribution(chunk_records, "label_source"),
            },
        })
    except FileNotFoundError as exc:
        return jsonify({"error": f"RAG 导出文件不存在: {exc}"}), 404
    except Exception as exc:
        return jsonify({"error": f"RAG 库读取失败: {exc}"}), 500


@app.route("/api/rag_library/books", methods=["GET"])
def rag_library_books():
    try:
        lib = _load_rag_library()
        books = _aggregate_books(lib["chunk_records"], lib["outline_records"])
        q = (request.args.get("q") or "").strip().lower()
        if q:
            books = [
                item for item in books
                if q in (item.get("book_id") or "").lower()
                or q in (item.get("title") or "").lower()
                or q in (item.get("source") or "").lower()
            ]
        return jsonify({"books": books})
    except Exception as exc:
        return jsonify({"error": f"小说列表读取失败: {exc}"}), 500


@app.route("/api/rag_library/book", methods=["GET"])
def rag_library_book():
    book_id = (request.args.get("book_id") or "").strip()
    if not book_id:
        return bad_request("缺少 book_id")
    try:
        lib = _load_rag_library()
        chunks = [record for record in lib["chunk_records"] if _book_matches(record, book_id)]
        outlines = [record for record in lib["outline_records"] if _book_matches(record, book_id)]
        if not chunks and not outlines:
            return jsonify({"error": "未找到对应小说"}), 404
        books = [item for item in _aggregate_books(chunks, outlines) if item["book_id"] == book_id]
        outline_by_type = {}
        for record in outlines:
            outline_by_type.setdefault(_record_meta(record).get("record_type") or "unknown", []).append(_normalize_rag_record(record))
        return jsonify({
            "book": books[0] if books else {"book_id": book_id},
            "chapters": _chapter_group(chunks),
            "outline_records": outline_by_type,
            "diagnostics": _book_diagnostics(chunks, outlines),
        })
    except Exception as exc:
        return jsonify({"error": f"小说详情读取失败: {exc}"}), 500


@app.route("/api/rag_library/search", methods=["GET"])
def rag_library_search():
    try:
        lib = _load_rag_library()
        records = list(lib["chunk_records"]) + list(lib["outline_records"])
        q = (request.args.get("q") or "").strip().lower()
        book_id = (request.args.get("book_id") or "").strip()
        chapter_no = (request.args.get("chapter_no") or "").strip()
        filters = {
            "record_type": (request.args.get("record_type") or "").strip(),
            "snippet_type": (request.args.get("snippet_type") or "").strip(),
            "scene_function_tag": (request.args.get("scene_function_tag") or "").strip(),
            "story_phase_tag": (request.args.get("story_phase_tag") or "").strip(),
            "semantic_tag": (request.args.get("semantic_tag") or "").strip(),
            "label_source": (request.args.get("label_source") or "").strip(),
        }
        limit = max(1, min(int(request.args.get("limit") or 80), 300))
        offset = max(0, int(request.args.get("offset") or 0))
        matched = []
        for record in records:
            meta = _record_meta(record)
            if book_id and _book_id(record) != book_id:
                continue
            if chapter_no and str(_chapter_no(record)) != chapter_no:
                continue
            if any(value and _safe_text(meta.get(key)) != value for key, value in filters.items()):
                continue
            haystack = "\n".join([
                _safe_text(record.get("document")),
                _safe_text(record.get("preview")),
                _safe_text(meta.get("retrieval_text")),
                _safe_text(meta.get("_search_text")),
                _safe_text(meta.get("plot_summary")),
                _safe_text(meta.get("title")),
                _safe_text(meta.get("source")),
                _safe_text(meta.get("book_id")),
            ]).lower()
            if q and q not in haystack:
                continue
            matched.append(record)
        page = matched[offset:offset + limit]
        return jsonify({
            "total": len(matched),
            "offset": offset,
            "limit": limit,
            "records": [_normalize_rag_record(record, include_full_text=False) for record in page],
        })
    except Exception as exc:
        return jsonify({"error": f"搜索失败: {exc}"}), 500


# ========================================
# OAuth 2.0 登录拦截 & 回调路由
# ========================================

@app.before_request
def check_login():
    """全局登录拦截器：OAuth 未启用时放行所有请求"""
    if not OAUTH_ENABLED:
        return  # OAuth 关闭时不拦截任何请求

    if app.config.get("TESTING") or app.config.get("MOCK_USER_ID"):
        return
    if request.headers.get("X-User-Id") or request.args.get("user_id"):
        return

    # CORS 预检请求（OPTIONS）必须放行，否则浏览器跨域请求会失败
    if request.method == 'OPTIONS':
        return

    # 白名单路径（OAuth 回调、健康检查等不需要登录）
    white_list = ['/auth/callback', '/auth/mock_login', '/auth/status', '/favicon.ico']
    for path in white_list:
        if request.path.startswith(path):
            return

    # 公开接口白名单（不需要登录即可访问的 API）
    public_api_list = [
        '/api/workflow/metadata',
        '/api/demo_text',
        '/api/me',
        '/api/rag_debug/references',
        '/api/rag_debug/reference',
        '/api/rag_library/manifest',
        '/api/rag_library/books',
        '/api/rag_library/book',
        '/api/rag_library/search',
    ]
    for path in public_api_list:
        if request.path == path:
            return

    # 对 /api/ 请求：未登录返回 401 JSON
    if request.path.startswith('/api/'):
        if 'user' not in session:
            return jsonify({
                "error": "未登录，请先通过看板授权登录",
                "login_required": True,
                "authorize_url": (
                    f"{KANBAN_BASE_URL}/oauth/authorize"
                    f"?clientId={KANBAN_CLIENT_ID}"
                    f"&redirectUri={KANBAN_REDIRECT_URI}"
                ),
            }), 401


@app.route('/auth/callback')
def auth_callback():
    """OAuth 回调：用 code 换取 accessToken，再获取用户信息，存入 Session"""
    code = request.args.get('code')
    if not code:
        return jsonify({"error": "授权失败：未获得 code"}), 400

    try:
        # 1. 用 code 换取 accessToken
        print(f"[OAuth] 正在用 code 换取 accessToken...", flush=True)
        token_resp = http_requests.post(
            f"{KANBAN_BASE_URL}/oauth/token",
            data={
                "clientId": KANBAN_CLIENT_ID,
                "clientSecret": KANBAN_CLIENT_SECRET,
                "code": code,
            },
            timeout=15,
        ).json()

        if token_resp.get('code') != 0:
            print(f"[OAuth] 令牌换取失败: {token_resp.get('msg')}", flush=True)
            return jsonify({"error": f"令牌换取失败: {token_resp.get('msg')}"}), 500

        access_token = token_resp['data']['accessToken']
        print(f"[OAuth] accessToken 获取成功, expiresIn={token_resp['data'].get('expiresIn')}", flush=True)

        # 2. 用 accessToken 获取用户信息
        user_resp = http_requests.get(
            f"{KANBAN_BASE_URL}/oauth/userinfo",
            params={"accessToken": access_token},
            timeout=15,
        ).json()

        if user_resp.get('code') != 0:
            print(f"[OAuth] 获取用户信息失败: {user_resp.get('msg')}", flush=True)
            return jsonify({"error": f"获取用户信息失败: {user_resp.get('msg')}"}), 500

        user_info = user_resp['data']
        print(f"[OAuth] 登录成功: userId={user_info.get('userId')}, userName={user_info.get('userName')}", flush=True)

        # 3. 存入 Flask Session
        session.permanent = True
        session['user'] = user_info

        # 4. 跳转回前端首页
        return redirect('/')

    except http_requests.exceptions.Timeout:
        print("[OAuth] 请求看板超时", flush=True)
        return jsonify({"error": "请求看板系统超时，请稍后重试"}), 504
    except Exception as e:
        print(f"[OAuth] 系统对接异常: {e}", flush=True)
        return jsonify({"error": f"系统对接异常: {str(e)}"}), 500


@app.route('/auth/status')
def auth_status():
    """检查当前登录状态（前端可用来判断是否已登录）"""
    user = session.get('user')
    if user:
        return jsonify({"logged_in": True, "user": user, "oauth_enabled": OAUTH_ENABLED})
    return jsonify({"logged_in": False, "oauth_enabled": OAUTH_ENABLED})


@app.route('/api/user/info', methods=['GET'])
def get_current_user():
    """前端获取当前登录用户信息"""
    user = session.get('user')
    if not user:
        if not OAUTH_ENABLED:
            return jsonify({"user": {"userId": 0, "userName": "开发模式", "loginName": "dev", "roles": ["admin"]}})
        return jsonify({"error": "未登录"}), 401
    return jsonify({"user": user})


@app.route('/api/user/logout', methods=['POST'])
def logout():
    """退出登录，清除 Session"""
    session.clear()
    return jsonify({"msg": "已退出登录"})


# 开发环境模拟登录（仅在 OAUTH_ENABLED=false 或 FLASK_ENV=development 时可用）
@app.route('/auth/mock_login')
def mock_login():
    """开发环境模拟登录，跳过 OAuth 流程"""
    if OAUTH_ENABLED and os.getenv('FLASK_ENV') != 'development':
        return jsonify({"error": "生产环境不允许模拟登录"}), 403

    session.permanent = True
    session['user'] = {
        "userId": 999,
        "loginName": "dev_test",
        "userName": "开发测试用户",
        "email": "dev@test.com",
        "roles": ["admin", "common"],
    }
    print("[OAuth] 模拟登录成功: dev_test", flush=True)
    return redirect('/')


def get_splitter_module():
    """懒加载拆解模块"""
    global _SPLITTER_MODULE
    if _SPLITTER_MODULE is None:
        from services.splitter import novel_splitter as mod
        _SPLITTER_MODULE = mod
        if SPLITTER_HOOK_TAGS_PATH.exists():
            _SPLITTER_MODULE.HOOK_TAGS_PATH = SPLITTER_HOOK_TAGS_PATH
    return _SPLITTER_MODULE


def get_writer_module():
    """懒加载写作模块"""
    global _WRITER_MODULE
    if _WRITER_MODULE is None:
        if REWRITE_ENGINE_DIR.exists():
            from services.rewrite_engine import bridge as mod
        else:
            from services.writer import novel_generator as mod
        _WRITER_MODULE = mod
    return _WRITER_MODULE


def infer_title_from_framework(framework_text: str) -> str:
    text = (framework_text or "").strip()
    if not text:
        return "改编新小说"

    patterns = [
        r"【标题】\s*[:：]\s*(.+)",
        r"【小说标题】\s*[:：]\s*(.+)",
        r"标题\s*[:：]\s*(.+)",
        r"一句话卖点\s*[:：]\s*(.+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            candidate = match.group(1).strip()
            if candidate:
                return candidate[:40]

    first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
    if first_line.startswith("【"):
        return "改编新小说"
    return first_line[:40] if first_line else "改编新小说"


def save_snapshot(step_name: str, data: dict):
    """保存工作流快照到 tests/snapshots/ 目录"""
    try:
        filepath = SNAPSHOT_DIR / f"{step_name}.json"
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(f"  [快照] 已保存 {step_name}.json", flush=True)
    except Exception as e:
        print(f"  [快照] 保存失败 {step_name}: {e}", flush=True)


def load_snapshot(step_name: str) -> dict | None:
    """加载工作流快照"""
    filepath = SNAPSHOT_DIR / f"{step_name}.json"
    if filepath.exists():
        with open(filepath, "r", encoding="utf-8") as f:
            return json.load(f)
    return None


def load_analysis_metadata() -> dict:
    """加载离线小说环境分析结果，供前端联动选择使用。"""
    default_data = {
        "worldviews": WORLDVIEW_OPTIONS,
        "worldview_genre_mapping": {key: [] for key in WORLDVIEW_OPTIONS},
        "worldview_scene_mapping": {key: [] for key in WORLDVIEW_OPTIONS},
        "scene_library": [],
        "source_file": str(ANALYSIS_FILE),
        "loaded": False,
    }

    if not ANALYSIS_FILE.exists():
        return default_data

    try:
        with open(ANALYSIS_FILE, "r", encoding="utf-8") as f:
            payload = json.load(f)

        summary = payload.get("summary", {})
        worldview_genre_mapping = summary.get("worldview_genre_mapping", {}) or {}
        worldview_scene_mapping = summary.get("worldview_scene_mapping", {}) or {}
        scene_library = summary.get("scene_library", []) or []
        scene_distribution = summary.get("scene_distribution", {}) or {}

        all_scenes_sorted = sorted(scene_distribution.keys(), key=lambda s: scene_distribution[s], reverse=True)

        return {
            "worldviews": WORLDVIEW_OPTIONS,
            "worldview_genre_mapping": {
                key: worldview_genre_mapping.get(key, []) for key in WORLDVIEW_OPTIONS
            },
            "worldview_scene_mapping": {
                key: worldview_scene_mapping.get(key, []) for key in WORLDVIEW_OPTIONS
            },
            "all_scenes": all_scenes_sorted,
            "scene_distribution": scene_distribution,
            "scene_library": scene_library,
            "source_file": str(ANALYSIS_FILE),
            "loaded": True,
        }
    except Exception:
        return default_data


ANALYSIS_METADATA = load_analysis_metadata()


def get_workflow_state_repository():
    return FileWorkflowStateRepository(WORKFLOW_STATE_DATA_DIR)


def get_task_service() -> TaskService:
    return TaskService(get_workflow_state_repository())


def get_step1_draft_service() -> Step1DraftService:
    return Step1DraftService(get_workflow_state_repository())


def get_step2_draft_service() -> Step2DraftService:
    return Step2DraftService(get_workflow_state_repository())


def get_step3_draft_service() -> Step3DraftService:
    return Step3DraftService(get_workflow_state_repository())


def get_step4_draft_service() -> Step4DraftService:
    return Step4DraftService(get_workflow_state_repository())


def get_current_user_payload() -> dict:
    query_user_id = request.args.get("user_id")
    if query_user_id:
        return {
            "user_id": str(query_user_id),
            "nickname": request.args.get("nickname") or str(query_user_id),
            "source": "query",
        }
    header_user_id = request.headers.get("X-User-Id")
    if header_user_id:
        return {
            "user_id": str(header_user_id),
            "nickname": request.headers.get("X-User-Nickname") or str(header_user_id),
            "source": "header",
        }
    user = session.get("user")
    if user:
        return {
            "user_id": str(user.get("userId") or user.get("user_id") or user.get("loginName") or "user"),
            "nickname": user.get("userName") or user.get("nickname") or user.get("loginName") or "用户",
            "source": "session",
        }
    if not OAUTH_ENABLED:
        return {"user_id": "999", "nickname": "LocalDev", "source": "mock"}
    return {"user_id": "anonymous", "nickname": "匿名用户", "source": "default"}


def create_write_job_record(job_id: str, title: str, model: str, enable_polish: bool) -> dict:
    now = time.time()
    job_dir = WRITE_JOB_OUTPUT_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    return {
        "job_id": job_id,
        "status": "queued",
        "title": title,
        "model": model,
        "enable_polish": enable_polish,
        "created_at": now,
        "updated_at": now,
        "current_stage": "排队中",
        "current_chapter": None,
        "chapter_count": 10,
        "completed_chapters": 0,
        "framework_text": "",
        "source_text": "",
        "blueprint": {},
        "chapter_plan": [],
        "outline_sources": [],
        "fewshot_sources": [],
        "fewshot_examples": [],
        "blueprint_path": "",
        "reference_json_path": "",
        "reference_md_path": "",
        "job_dir": str(job_dir),
        "chapters": [],
        "output_path": "",
        "novel_text": "",
        "word_count": 0,
        "error": "",
        "intro_text": "",
    }


def normalize_intro_text(text: str) -> str:
    intro = str(text or "").strip()
    if not intro:
        return ""
    intro = re.sub(r"^\s*[#*]*\s*导语\s*[:：]?\s*", "", intro).strip()
    return intro


def with_intro_prefixed(text: str, intro_text: str) -> str:
    intro = normalize_intro_text(intro_text)
    body = str(text or "").strip()
    if not intro:
        return body
    if not body:
        return intro
    if body.startswith(intro):
        return body
    return f"{intro}\n\n{body}"


def apply_intro_to_job_payload(job: dict) -> dict:
    payload = deepcopy(job)
    intro = normalize_intro_text(payload.get("intro_text", ""))
    if not intro:
        return payload
    payload["intro_text"] = intro
    for chapter in payload.get("chapters") or []:
        if int(chapter.get("chapter", 0) or 0) != 1:
            continue
        visible_text = with_intro_prefixed(chapter.get("text") or chapter.get("generated_text") or "", intro)
        generated_text = with_intro_prefixed(chapter.get("generated_text") or chapter.get("text") or "", intro)
        chapter["text"] = visible_text
        chapter["generated_text"] = generated_text
        chapter["word_count"] = len("".join(visible_text.split()))
        break
    return payload


def upsert_job_chapter(job: dict, chapter_no: int) -> dict:
    chapters = job.setdefault("chapters", [])
    for chapter in chapters:
        if int(chapter.get("chapter", 0)) == int(chapter_no):
            return chapter

    chapter = {
        "chapter": int(chapter_no),
        "status": "pending",
        "plot": "",
        "emotion": "",
        "hook": "",
        "budget": 0,
        "text": "",
        "generated_text": "",
        "word_count": 0,
        "checkpoint_path": "",
        "summary": {},
        "scene_card": {},
        "reference": {},
        "edited": False,
        "saved_text_path": "",
        "saved_at": None,
        "regenerate_count": 0,
    }
    chapters.append(chapter)
    chapters.sort(key=lambda item: int(item.get("chapter", 0)))
    return chapter


def get_write_job_dir(job: dict) -> Path:
    raw_dir = str(job.get("job_dir") or "").strip()
    target = Path(raw_dir) if raw_dir else WRITE_JOB_OUTPUT_DIR / str(job.get("job_id") or "unknown")
    target.mkdir(parents=True, exist_ok=True)
    return target


def persist_write_job_state(job: dict) -> None:
    target = get_write_job_dir(job) / "job_state.json"
    payload = deepcopy(job)
    try:
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:
        print(f"[Warn] 写入 job_state 失败 {job.get('job_id')}: {exc}", flush=True)


def persist_chapter_edit(job: dict, chapter: dict) -> str:
    chapter_no = int(chapter.get("chapter", 0) or 0)
    target = get_write_job_dir(job) / f"chapter_{chapter_no:02d}_edited.txt"
    target.write_text(str(chapter.get("text", "") or ""), encoding="utf-8")
    chapter["saved_text_path"] = str(target)
    chapter["saved_at"] = time.time()
    persist_write_job_state(job)
    return str(target)


def run_write_job(
    job_id: str,
    framework_text: str,
    title: str,
    model: str,
    enable_polish: bool,
    source_text: str = "",
):
    try:
        writer_mod = get_writer_module()
        final_title = title or infer_title_from_framework(framework_text)

        def on_progress(event: dict):
            with WRITE_JOBS_LOCK:
                job = WRITE_JOBS.get(job_id)
                if not job:
                    return

                job["updated_at"] = time.time()
                event_name = str(event.get("event", "")).strip()

                if event_name == "started":
                    job["status"] = "running"
                    job["current_stage"] = "正在准备蓝图与章节规划"
                    job["title"] = event.get("title", final_title) or final_title
                    job["framework_text"] = framework_text
                    job["source_text"] = source_text
                    persist_write_job_state(job)
                    return

                if event_name == "blueprint_ready":
                    job["current_stage"] = "蓝图完成，正在构建章节规划"
                    job["blueprint"] = event.get("blueprint") or {}
                    job["outline_sources"] = event.get("outline_sources") or []
                    job["fewshot_sources"] = event.get("fewshot_sources") or []
                    job["fewshot_examples"] = event.get("fewshot_examples") or []
                    persist_write_job_state(job)
                    return

                if event_name == "plan_ready":
                    plan = event.get("plan") or []
                    job["chapter_count"] = int(event.get("chapter_count") or len(plan) or 10)
                    job["chapter_plan"] = plan
                    job["chapters"] = []
                    for index, item in enumerate(plan, start=1):
                        chapter = upsert_job_chapter(job, int(item.get("chapter", 0) or index))
                        chapter["plot"] = str(item.get("plot", "")).strip()
                        chapter["emotion"] = str(item.get("emotion", "")).strip()
                        chapter["hook"] = str(item.get("hook", "")).strip()
                    job["current_stage"] = "章节规划完成，开始逐章写作"
                    persist_write_job_state(job)
                    return

                if event_name == "chapter_reference_ready":
                    chapter_no = int(event.get("chapter", 0) or 0)
                    chapter = upsert_job_chapter(job, chapter_no)
                    chapter["scene_card"] = event.get("scene_card") or {}
                    chapter["reference"] = event.get("reference") or {}
                    persist_write_job_state(job)
                    return

                if event_name == "chapter_started":
                    chapter_no = int(event.get("chapter", 0) or 0)
                    chapter = upsert_job_chapter(job, chapter_no)
                    chapter["status"] = "generating"
                    chapter["plot"] = str(event.get("plot", "")).strip()
                    chapter["emotion"] = str(event.get("emotion", "")).strip()
                    chapter["hook"] = str(event.get("hook", "")).strip()
                    chapter["budget"] = int(event.get("budget", 0) or 0)
                    job["current_chapter"] = chapter_no
                    job["current_stage"] = f"正在生成第 {chapter_no} 章"
                    persist_write_job_state(job)
                    return

                if event_name == "chapter_completed":
                    chapter_no = int(event.get("chapter", 0) or 0)
                    chapter = upsert_job_chapter(job, chapter_no)
                    chapter["status"] = "completed"
                    chapter["plot"] = str(event.get("plot", "")).strip()
                    chapter["emotion"] = str(event.get("emotion", "")).strip()
                    chapter["hook"] = str(event.get("hook", "")).strip()
                    chapter["generated_text"] = str(event.get("text", "") or "")
                    if not chapter.get("edited"):
                        chapter["text"] = chapter["generated_text"]
                    chapter["word_count"] = int(event.get("word_count", 0) or 0)
                    chapter["checkpoint_path"] = str(event.get("checkpoint_path", "") or "")
                    chapter["summary"] = event.get("summary") or {}
                    chapter["scene_card"] = event.get("scene_card") or chapter.get("scene_card") or {}
                    chapter["reference"] = event.get("reference") or chapter.get("reference") or {}
                    job["completed_chapters"] = len([item for item in job["chapters"] if item.get("status") == "completed"])
                    job["current_chapter"] = chapter_no
                    job["current_stage"] = f"已完成第 {chapter_no} 章"
                    persist_write_job_state(job)
                    return

                if event_name == "completed":
                    job["status"] = "completed"
                    job["current_stage"] = "整本正文生成完成"
                    job["current_chapter"] = None
                    job["output_path"] = str(event.get("output_path", "") or "")
                    job["novel_text"] = str(event.get("novel_text", "") or "")
                    job["word_count"] = int(event.get("word_count", 0) or 0)
                    job["intro_text"] = normalize_intro_text(event.get("intro_text") or job.get("intro_text") or "")
                    job["blueprint"] = event.get("blueprint") or job.get("blueprint") or {}
                    job["chapter_plan"] = event.get("plan") or job.get("chapter_plan") or []
                    job["blueprint_path"] = str(event.get("blueprint_path", "") or "")
                    job["reference_json_path"] = str(event.get("reference_json_path", "") or "")
                    job["reference_md_path"] = str(event.get("reference_md_path", "") or "")
                    chapters = event.get("chapters") or []
                    for item in chapters:
                        chapter = upsert_job_chapter(job, int(item.get("chapter", 0) or 0))
                        chapter["status"] = "completed"
                        chapter["generated_text"] = str(item.get("text", "") or "")
                        if not chapter.get("edited"):
                            chapter["text"] = chapter["generated_text"]
                        chapter["word_count"] = int(item.get("word_count", 0) or 0)
                        chapter["reference"] = item.get("reference") or chapter.get("reference") or {}
                    job["completed_chapters"] = len([item for item in job["chapters"] if item.get("status") == "completed"])
                    persist_write_job_state(job)

        with WRITE_JOBS_LOCK:
            current_job = WRITE_JOBS.get(job_id) or {}
            intro_text = str(current_job.get("intro_text", "") or "")
            source_text = source_text or str(current_job.get("source_text", "") or "")

        output_path = writer_mod.generate_novel(
            outline=framework_text,
            title=final_title,
            model=model,
            input_filename=final_title,
            enable_polish=enable_polish,
            intro_text=intro_text,
            source_text=source_text,
            progress_callback=on_progress,
        )

        with WRITE_JOBS_LOCK:
            job = WRITE_JOBS.get(job_id)
            if job and not job.get("output_path"):
                output_file = Path(output_path)
                novel_text = output_file.read_text(encoding="utf-8") if output_file.exists() else ""
                word_count = writer_mod.count_chars(novel_text) if novel_text else 0
                job["status"] = "completed"
                job["current_stage"] = "整本正文生成完成"
                job["output_path"] = str(output_file)
                job["novel_text"] = novel_text
                job["word_count"] = word_count
                job["completed_chapters"] = len([item for item in job.get("chapters", []) if item.get("status") == "completed"])
                persist_write_job_state(job)

        save_snapshot("step9_written_novel", {"job_id": job_id, "title": final_title, "model": model})
        print(f"========== [Pipeline Step 8] 小说正文任务完成: {job_id} ==========\n", flush=True)
    except Exception as e:
        with WRITE_JOBS_LOCK:
            job = WRITE_JOBS.get(job_id)
            if job:
                job["status"] = "error"
                job["error"] = f"小说正文生成失败: {str(e)}"
                job["current_stage"] = "生成失败"
                job["updated_at"] = time.time()
                persist_write_job_state(job)
        print(f"[Error] 小说正文任务失败 {job_id}: {e}", flush=True)


def run_regenerate_chapter_job(job_id: str, chapter_no: int):
    try:
        writer_mod = get_writer_module()
        with WRITE_JOBS_LOCK:
            job = WRITE_JOBS.get(job_id)
            if not job:
                raise RuntimeError("未找到对应的正文生成任务")
            framework_text = str(job.get("framework_text") or "").strip()
            if not framework_text:
                raise RuntimeError("缺少任务框架文本，无法单章重生成")
            blueprint = deepcopy(job.get("blueprint") or {})
            plan = deepcopy(job.get("chapter_plan") or [])
            if not blueprint or not plan:
                raise RuntimeError("缺少蓝图或章节规划，无法单章重生成")
            existing_prefix = []
            for prefix_no in range(1, chapter_no):
                prefix_chapter = upsert_job_chapter(job, prefix_no)
                existing_prefix.append(str(prefix_chapter.get("generated_text") or prefix_chapter.get("text") or ""))
            previous_summary = {}
            if chapter_no > 1:
                prev = upsert_job_chapter(job, chapter_no - 1)
                previous_summary = deepcopy(prev.get("summary") or {})

            target = upsert_job_chapter(job, chapter_no)
            target["status"] = "generating"
            target["edited"] = False
            target["saved_text_path"] = ""
            target["saved_at"] = None
            target["text"] = ""
            target["generated_text"] = ""
            for later_no in range(chapter_no + 1, len(plan) + 1):
                later = upsert_job_chapter(job, later_no)
                later["status"] = "pending"
                later["text"] = ""
                later["generated_text"] = ""
                later["word_count"] = 0
                later["checkpoint_path"] = ""
                later["summary"] = {}
                later["scene_card"] = {}
                later["reference"] = {}
                later["edited"] = False
                later["saved_text_path"] = ""
                later["saved_at"] = None
            job["status"] = "running"
            job["current_chapter"] = chapter_no
            job["current_stage"] = f"正在重生成第 {chapter_no} 章"
            job["completed_chapters"] = len([item for item in job["chapters"] if int(item.get("chapter", 0) or 0) < chapter_no and item.get("status") == "completed"])
            persist_write_job_state(job)

        def on_progress(event: dict):
            with WRITE_JOBS_LOCK:
                job = WRITE_JOBS.get(job_id)
                if not job:
                    return
                job["updated_at"] = time.time()
                event_name = str(event.get("event", "")).strip()
                chapter = upsert_job_chapter(job, chapter_no)
                if event_name == "chapter_reference_ready":
                    chapter["scene_card"] = event.get("scene_card") or {}
                    chapter["reference"] = event.get("reference") or {}
                    persist_write_job_state(job)
                    return
                if event_name == "chapter_started":
                    chapter["status"] = "generating"
                    chapter["plot"] = str(event.get("plot", "")).strip()
                    chapter["emotion"] = str(event.get("emotion", "")).strip()
                    chapter["hook"] = str(event.get("hook", "")).strip()
                    chapter["budget"] = int(event.get("budget", 0) or 0)
                    job["current_stage"] = f"正在重生成第 {chapter_no} 章"
                    persist_write_job_state(job)
                    return
                if event_name == "chapter_completed":
                    chapter["status"] = "completed"
                    chapter["plot"] = str(event.get("plot", "")).strip()
                    chapter["emotion"] = str(event.get("emotion", "")).strip()
                    chapter["hook"] = str(event.get("hook", "")).strip()
                    chapter["text"] = str(event.get("text", "") or "")
                    chapter["generated_text"] = chapter["text"]
                    chapter["word_count"] = int(event.get("word_count", 0) or 0)
                    chapter["checkpoint_path"] = str(event.get("checkpoint_path", "") or "")
                    chapter["summary"] = event.get("summary") or {}
                    chapter["scene_card"] = event.get("scene_card") or chapter.get("scene_card") or {}
                    chapter["reference"] = event.get("reference") or chapter.get("reference") or {}
                    chapter["edited"] = False
                    chapter["regenerate_count"] = int(chapter.get("regenerate_count", 0) or 0) + 1
                    chapter["saved_text_path"] = ""
                    chapter["saved_at"] = None
                    job["current_stage"] = f"第 {chapter_no} 章已重生成"
                    job["completed_chapters"] = len([item for item in job["chapters"] if item.get("status") == "completed"])
                    persist_write_job_state(job)

        result = writer_mod.regenerate_chapter(
            outline=framework_text,
            title=str(job.get("title") or infer_title_from_framework(framework_text)),
            blueprint=blueprint,
            plan=plan,
            chapter_no=chapter_no,
            previous_summary=previous_summary,
            existing_chapters=existing_prefix,
            model=str(job.get("model") or "volc"),
            enable_polish=bool(job.get("enable_polish", True)),
            progress_callback=on_progress,
        )

        with WRITE_JOBS_LOCK:
            job = WRITE_JOBS.get(job_id)
            if job:
                chapter = upsert_job_chapter(job, chapter_no)
                chapter["status"] = "completed"
                chapter["text"] = str(result.get("text", "") or "")
                chapter["generated_text"] = chapter["text"]
                chapter["word_count"] = int(result.get("word_count", 0) or 0)
                chapter["checkpoint_path"] = str(result.get("checkpoint_path", "") or "")
                chapter["summary"] = result.get("summary") or {}
                chapter["scene_card"] = result.get("scene_card") or {}
                chapter["reference"] = result.get("reference") or {}
                chapter["edited"] = False
                job["current_chapter"] = chapter_no
                job["current_stage"] = f"第 {chapter_no} 章已重生成"
                job["status"] = "running"
                job["completed_chapters"] = len([item for item in job["chapters"] if item.get("status") == "completed"])
                persist_write_job_state(job)
    except Exception as e:
        with WRITE_JOBS_LOCK:
            job = WRITE_JOBS.get(job_id)
            if job:
                job["status"] = "error"
                job["error"] = f"章节重生成失败: {str(e)}"
                job["current_stage"] = "章节重生成失败"
                job["updated_at"] = time.time()
                persist_write_job_state(job)
        print(f"[Error] 单章重生成失败 {job_id} / 第{chapter_no}章: {e}", flush=True)


def bad_request(message: str):
    return jsonify({"error": message}), 400


def extract_section_text(text: str, section_title: str) -> str:
    """从标准拆解文本中提取指定章节内容。"""
    if not text:
        return ""
    pattern = rf"【[^】]*{re.escape(section_title)}[^】]*】\s*([\s\S]*?)(?=\n\s*【[^】]+】|$)"
    match = re.search(pattern, text)
    return match.group(1).strip() if match else ""


def infer_outline_analysis_from_text(text: str, parsed_outline: dict | None = None) -> dict:
    """LLM 元信息分析失败时，从拆解文本中做本地兜底提取。"""
    parsed_outline = parsed_outline or {}
    raw_text = text or parsed_outline.get("raw_text") or ""

    worldview_text = (
        parsed_outline.get("worldview")
        or extract_section_text(raw_text, "世界观")
        or parsed_outline.get("environment")
        or ""
    )
    original_worldview = ""
    for option in WORLDVIEW_OPTIONS:
        if option in worldview_text:
            original_worldview = option
            break
    if not original_worldview and ("都市" in worldview_text or "当代" in worldview_text):
        original_worldview = "现代"

    hook_section = extract_section_text(raw_text, "核心梗")
    original_genre = ""
    genre_patterns = [
        r"【?题材】?\s*[:：]\s*([^\n，,；;、]+)",
        r"题材\s*[:：]\s*([^\n，,；;、]+)",
        r"【?核心梗】?\s*[:：]\s*([^\n]+)",
    ]
    for pattern in genre_patterns:
        match = re.search(pattern, raw_text)
        if match:
            candidate = match.group(1).strip()
            if candidate:
                original_genre = re.split(r"[、，,；;\s]+", candidate)[0].strip()
                break
    if not original_genre and hook_section:
        cleaned = re.sub(r"【?核心梗】?\s*[:：]?", "", hook_section).strip()
        original_genre = re.split(r"[、，,；;\n\s]+", cleaned)[0].strip()

    full_for_audience = raw_text + "\n" + json.dumps(parsed_outline, ensure_ascii=False)
    original_audience = "女频" if "女频" in full_for_audience else ("男频" if "男频" in full_for_audience else "")

    background = (
        parsed_outline.get("story_summary", {}).get("background", "")
        if isinstance(parsed_outline.get("story_summary"), dict)
        else ""
    )
    scene_text = extract_section_text(raw_text, "故事背景") or background or parsed_outline.get("environment") or ""
    original_core_scene = ""
    if scene_text:
        first_part = re.split(r"[+＋。；;\n]", scene_text)[0].strip()
        first_part = re.sub(r"^(现代|都市|现代都市|古代|年代|未来|玄幻)", "", first_part).strip(" ，,。")
        original_core_scene = first_part or scene_text.strip()

    return {
        "original_worldview": original_worldview,
        "original_audience": original_audience,
        "original_genre": original_genre,
        "original_core_scene": original_core_scene,
    }


def merge_outline_analysis_with_fallback(text: str, result: dict) -> dict:
    """补齐 outline_analysis 中为空的字段，避免前端保持原样拿不到数据。"""
    fallback = infer_outline_analysis_from_text(text, result.get("parsed_outline") or {})
    analysis = result.get("outline_analysis") or {}
    if not isinstance(analysis, dict):
        analysis = {}

    for key, value in fallback.items():
        if not str(analysis.get(key) or "").strip() and value:
            analysis[key] = value

    result["outline_analysis"] = analysis
    return result


# ========================================
# 新线性工作流接口
# ========================================


@app.route("/api/me", methods=["GET"])
def current_user():
    return jsonify(get_current_user_payload())


@app.route("/api/tasks", methods=["GET"])
def task_list():
    user = get_current_user_payload()
    items = get_task_service().list_tasks(user["user_id"])
    return jsonify({"items": items})


@app.route("/api/workflow/step1/save", methods=["POST"])
def workflow_step1_save():
    data = request.get_json()
    if not data:
        return bad_request("请提供第一页保存数据")
    user = get_current_user_payload()
    try:
        result = get_step1_draft_service().save(user["user_id"], data)
    except ValueError as e:
        return bad_request(str(e))
    return jsonify(result)


@app.route("/api/workflow/step1/load", methods=["GET"])
def workflow_step1_load():
    task_id = str(request.args.get("task_id") or "").strip()
    if not task_id:
        return bad_request("请提供 task_id")
    user = get_current_user_payload()
    try:
        result = get_step1_draft_service().load(user["user_id"], task_id)
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    return jsonify(result)


@app.route("/api/workflow/step2/save", methods=["POST"])
def workflow_step2_save():
    data = request.get_json()
    if not data:
        return bad_request("请提供第二阶段保存数据")
    user = get_current_user_payload()
    try:
        result = get_step2_draft_service().save(user["user_id"], data)
    except ValueError as e:
        return bad_request(str(e))
    return jsonify(result)


@app.route("/api/workflow/step2/load", methods=["GET"])
def workflow_step2_load():
    task_id = str(request.args.get("task_id") or "").strip()
    if not task_id:
        return bad_request("请提供 task_id")
    user = get_current_user_payload()
    try:
        result = get_step2_draft_service().load(user["user_id"], task_id)
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    return jsonify(result)


@app.route("/api/workflow/step3/save", methods=["POST"])
def workflow_step3_save():
    data = request.get_json()
    if not data:
        return bad_request("请提供第三阶段保存数据")
    user = get_current_user_payload()
    try:
        result = get_step3_draft_service().save(user["user_id"], data)
    except ValueError as e:
        return bad_request(str(e))
    return jsonify(result)


@app.route("/api/workflow/step3/load", methods=["GET"])
def workflow_step3_load():
    task_id = str(request.args.get("task_id") or "").strip()
    if not task_id:
        return bad_request("请提供 task_id")
    user = get_current_user_payload()
    try:
        result = get_step3_draft_service().load(user["user_id"], task_id)
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    return jsonify(result)


@app.route("/api/workflow/step4/save", methods=["POST"])
def workflow_step4_save():
    data = request.get_json()
    if not data:
        return bad_request("请提供第四阶段保存数据")
    user = get_current_user_payload()
    try:
        result = get_step4_draft_service().save(user["user_id"], data)
    except ValueError as e:
        return bad_request(str(e))
    return jsonify(result)


@app.route("/api/workflow/step4/load", methods=["GET"])
def workflow_step4_load():
    task_id = str(request.args.get("task_id") or "").strip()
    if not task_id:
        return bad_request("请提供 task_id")
    user = get_current_user_payload()
    try:
        result = get_step4_draft_service().load(user["user_id"], task_id)
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    return jsonify(result)


@app.route("/api/workflow/step4/intro/generate_first", methods=["POST"])
def workflow_step4_intro_generate_first():
    data = request.get_json()
    if not data:
        return bad_request("请提供请求数据")
    original_text = (data.get("original_intro_text") or "").strip()
    if not original_text:
        return bad_request("请提供原始导语文本")
    metadata = {}
    if data.get("genre"):
        metadata["type"] = data.get("genre")
    if data.get("style"):
        metadata["style"] = data.get("style")
    try:
        candidates = intro_editor.generate_first_sentences(original_text, metadata)
        return jsonify({"candidates": candidates})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/workflow/step4/intro/restructure", methods=["POST"])
def workflow_step4_intro_restructure():
    data = request.get_json()
    if not data:
        return bad_request("请提供请求数据")
    original_text = (data.get("original_intro_text") or "").strip()
    first_sentence = (data.get("first_sentence") or "").strip()
    if not original_text or not first_sentence:
        return bad_request("请提供原始导语和选定的第一句话")
    metadata = {}
    if data.get("genre"):
        metadata["type"] = data.get("genre")
    if data.get("style"):
        metadata["style"] = data.get("style")
    try:
        result = intro_editor.restructure_intro(original_text, first_sentence, metadata)
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/workflow/step4/intro/polish", methods=["POST"])
def workflow_step4_intro_polish():
    data = request.get_json()
    if not data:
        return bad_request("请提供请求数据")
    draft_text = (data.get("draft_text") or "").strip()
    original_text = (data.get("original_intro_text") or "").strip()
    if not draft_text:
        return bad_request("请提供待润色的导语文本")
    selected_skills = data.get("selected_skills") or None
    try:
        result = intro_editor.polish_sentences(draft_text, original_text, selected_skills)
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/workflow/metadata", methods=["GET"])
def workflow_metadata():
    """返回世界观 / 题材 / 场景联动元数据。"""
    return jsonify(ANALYSIS_METADATA)


@app.route("/api/workflow/parse", methods=["POST"])
def workflow_parse():
    """解析爆款小说拆解输入 + 同时抽取人物关系（合并为一次请求）"""
    print("\n========== [Step 1] 开始解析爆款小说拆解文本 + 人物关系抽取 ==========", flush=True)
    data = request.get_json()

    if not data:
        return bad_request("请提供请求数据")

    text = (data.get("text") or "").strip()
    model = data.get("model", "volcengine")

    if not text:
        return bad_request("请输入爆款小说拆解结果")
    if len(text) < 80:
        return bad_request("输入内容过短，请至少提供较完整的爆款小说拆解内容")

    result = extractor.parse_and_extract(text=text, model=model)
    parsed_outline = result.get("parsed_outline", {})

    if "error" in parsed_outline and not parsed_outline.get("raw_text"):
        return jsonify({"error": parsed_outline.get("error", "解析失败")}), 500

    save_snapshot("step1_parse", {
        "input": {"text": text[:500] + "...(truncated)" if len(text) > 500 else text},
        "output": result,
    })

    print("========== [Step 1] 解析 + 人物关系抽取完成 ==========\n", flush=True)
    return jsonify(result)


@app.route("/api/workflow/relationships", methods=["POST"])
def workflow_relationships():
    """提取人物关系"""
    data = request.get_json()
    if not data:
        return bad_request("请提供请求数据")

    outline_text = (data.get("outline_text") or "").strip()
    model = data.get("model", "volcengine")
    if not outline_text:
        return bad_request("请先提供爆款小说拆解内容")

    result = extractor.extract_relationships_from_outline(outline_text=outline_text, model=model)
    if "error" in result:
        return jsonify(result), 500
    return jsonify(result)


@app.route("/api/workflow/environment", methods=["POST"])
def workflow_environment():
    """基于世界观和题材生成 3 个候选小说方向。"""
    data = request.get_json()
    if not data:
        return bad_request("请提供请求数据")

    original_outline_text = (data.get("original_outline_text") or "").strip()
    parsed_outline = data.get("parsed_outline") or {}
    relationship_data = data.get("relationship_data") or {}
    selected_worldview = (data.get("selected_worldview") or "").strip()
    selected_genres = data.get("selected_genres") or []
    user_note = (data.get("user_note") or "").strip()
    model = data.get("model", "volcengine")

    if not original_outline_text:
        return bad_request("缺少原始爆款拆解文本")
    if not parsed_outline:
        return bad_request("缺少已解析的爆款拆解结构")
    if not relationship_data:
        return bad_request("缺少人物关系数据")
    if selected_worldview not in WORLDVIEW_OPTIONS:
        return bad_request("请选择有效的世界观")
    if not isinstance(selected_genres, list):
        return bad_request("题材参数格式错误")

    target_audience = (data.get("target_audience") or "").strip()
    selected_genres = [str(item).strip() for item in selected_genres if str(item).strip()]
    if not selected_genres:
        return bad_request("请至少选择一个题材")
    if len(selected_genres) > 1:
        return bad_request("题材最多只能选择 1 个")

    result = extractor.replace_environment(
        original_outline_text=original_outline_text,
        parsed_outline=parsed_outline,
        relationship_data=relationship_data,
        target_environment=user_note,
        selected_worldview=selected_worldview,
        selected_genres=selected_genres,
        target_audience=target_audience,
        model=model,
    )

    if "error" in result:
        return jsonify(result), 500

    save_snapshot("step5_environment", {
        "input": {"selected_worldview": selected_worldview, "selected_genres": selected_genres},
        "output": result,
    })

    result["selected_worldview"] = selected_worldview
    result["selected_genres"] = selected_genres
    return jsonify(result)


@app.route("/api/workflow/environment_bundle", methods=["POST"])
def workflow_environment_bundle():
    """合并生成候选方向 + 场景推荐 + 人物替换"""
    data = request.get_json()
    if not data:
        return bad_request("请提供请求数据")

    original_outline_text = (data.get("original_outline_text") or "").strip()
    parsed_outline = data.get("parsed_outline") or {}
    relationship_data = data.get("relationship_data") or {}
    selected_worldview = (data.get("selected_worldview") or "").strip()
    selected_genres = data.get("selected_genres") or []
    target_audience = (data.get("target_audience") or "").strip()
    scene_pool = data.get("scene_pool") or []
    user_note = (data.get("user_note") or "").strip()
    user_instruction = (data.get("user_instruction") or "").strip()
    model = data.get("model", "volcengine")

    if not original_outline_text:
        return bad_request("缺少原始爆款拆解文本")
    if not parsed_outline:
        return bad_request("缺少已解析的爆款拆解结构")
    if not relationship_data:
        return bad_request("缺少人物关系数据")
    if selected_worldview not in WORLDVIEW_OPTIONS:
        return bad_request("请选择有效的世界观")
    if not isinstance(selected_genres, list):
        return bad_request("题材参数格式错误")

    selected_genres = [str(item).strip() for item in selected_genres if str(item).strip()]
    if not selected_genres:
        return bad_request("请至少选择一个题材")
    if len(selected_genres) > 1:
        return bad_request("题材最多只能选择 1 个")

    if not isinstance(scene_pool, list) or not scene_pool:
        scene_pool = ANALYSIS_METADATA.get("all_scenes") or ANALYSIS_METADATA.get("worldview_scene_mapping", {}).get(selected_worldview, [])[:80]

    result = extractor.generate_environment_characters_bundle(
        original_outline_text=original_outline_text,
        parsed_outline=parsed_outline,
        relationship_data=relationship_data,
        target_environment=user_note,
        selected_worldview=selected_worldview,
        selected_genres=selected_genres,
        target_audience=target_audience,
        scene_pool=scene_pool,
        user_instruction=user_instruction,
        model=model,
    )

    if "error" in result:
        return jsonify(result), 500

    save_snapshot("step5_bundle", {
        "input": {"selected_worldview": selected_worldview, "selected_genres": selected_genres},
        "output": result,
    })

    return jsonify(result)


@app.route("/api/workflow/characters", methods=["POST"])
def workflow_characters():
    """替换人物信息"""
    data = request.get_json()
    if not data:
        return bad_request("请提供请求数据")

    parsed_outline = data.get("parsed_outline") or {}
    relationship_data = data.get("relationship_data") or {}
    environment_result = data.get("environment_result") or {}
    user_instruction = (data.get("user_instruction") or "").strip()
    target_audience = (data.get("target_audience") or "").strip()
    model = data.get("model", "volcengine")

    if not parsed_outline:
        return bad_request("缺少已解析的爆款拆解结构")
    if not relationship_data:
        return bad_request("缺少人物关系数据")
    if not environment_result:
        return bad_request("缺少候选小说方向 / 场景数据")

    result = extractor.replace_characters_with_constraints(
        parsed_outline=parsed_outline,
        relationship_data=relationship_data,
        environment_result=environment_result,
        user_instruction=user_instruction,
        target_audience=target_audience,
        model=model,
    )

    if "error" in result:
        return jsonify(result), 500

    save_snapshot("step6_characters", {"output": result})
    return jsonify(result)


@app.route("/api/workflow/storyline", methods=["POST"])
def workflow_storyline():
    """生成新的故事主线"""
    data = request.get_json()
    if not data:
        return bad_request("请提供请求数据")

    parsed_outline = data.get("parsed_outline") or {}
    environment_result = data.get("environment_result") or {}
    character_result = data.get("character_result") or {}
    user_instruction = (data.get("user_instruction") or "").strip()
    target_audience = (data.get("target_audience") or "").strip()
    model = data.get("model", "volcengine")

    if not parsed_outline:
        return bad_request("缺少已解析的爆款拆解结构")
    if not environment_result:
        return bad_request("缺少候选小说方向 / 场景结果")
    if not character_result:
        return bad_request("缺少人物替换结果")

    result = extractor.generate_new_storyline(
        parsed_outline=parsed_outline,
        environment_result=environment_result,
        character_result=character_result,
        user_instruction=user_instruction,
        target_audience=target_audience,
        model=model,
    )

    if "error" in result:
        return jsonify(result), 500

    save_snapshot("step7_storyline", {"output": result})
    return jsonify(result)


@app.route("/api/workflow/framework_bundle", methods=["POST"])
def workflow_framework_bundle():
    """合并生成新的故事主线 + 完整小说框架"""
    data = request.get_json()
    if not data:
        return bad_request("请提供请求数据")

    original_outline_text = (data.get("original_outline_text") or "").strip()
    parsed_outline = data.get("parsed_outline") or {}
    relationship_data = data.get("relationship_data") or {}
    environment_result = data.get("environment_result") or {}
    character_result = data.get("character_result") or {}
    user_instruction = (data.get("user_instruction") or "").strip()
    target_audience = (data.get("target_audience") or "").strip()
    model = data.get("model", "volcengine")

    if not original_outline_text:
        return bad_request("缺少原始爆款拆解文本")
    if not parsed_outline:
        return bad_request("缺少已解析的爆款拆解结构")
    if not relationship_data:
        return bad_request("缺少人物关系数据")
    if not environment_result:
        return bad_request("缺少候选小说方向 / 场景结果")
    if not character_result:
        return bad_request("缺少人物替换结果")

    result = extractor.generate_full_framework_bundle(
        original_outline_text=original_outline_text,
        parsed_outline=parsed_outline,
        relationship_data=relationship_data,
        environment_result=environment_result,
        character_result=character_result,
        user_instruction=user_instruction,
        target_audience=target_audience,
        model=model,
    )

    if "error" in result:
        return jsonify(result), 500

    save_snapshot("step6_framework_bundle", {"output": result})
    return jsonify(result)


@app.route("/api/workflow/framework", methods=["POST"])
def workflow_framework():
    """生成新的完整小说框架"""
    data = request.get_json()
    if not data:
        return bad_request("请提供请求数据")

    original_outline_text = (data.get("original_outline_text") or "").strip()
    parsed_outline = data.get("parsed_outline") or {}
    relationship_data = data.get("relationship_data") or {}
    environment_result = data.get("environment_result") or {}
    character_result = data.get("character_result") or {}
    storyline_result = data.get("storyline_result") or {}
    user_instruction = (data.get("user_instruction") or "").strip()
    target_audience = (data.get("target_audience") or "").strip()
    model = data.get("model", "volcengine")

    if not original_outline_text:
        return bad_request("缺少原始爆款拆解文本")
    if not parsed_outline:
        return bad_request("缺少已解析的爆款拆解结构")
    if not relationship_data:
        return bad_request("缺少人物关系数据")
    if not environment_result:
        return bad_request("缺少候选小说方向 / 场景结果")
    if not character_result:
        return bad_request("缺少人物替换结果")
    if not storyline_result:
        return bad_request("缺少新故事主线结果")

    result = extractor.generate_new_framework(
        original_outline_text=original_outline_text,
        parsed_outline=parsed_outline,
        relationship_data=relationship_data,
        environment_result=environment_result,
        character_result=character_result,
        storyline_result=storyline_result,
        user_instruction=user_instruction,
        target_audience=target_audience,
        model=model,
    )

    if "error" in result:
        return jsonify(result), 500

    save_snapshot("step8_framework", {"output": result})
    return jsonify(result)


# ========================================
# 完整链路接口
# ========================================


@app.route("/api/pipeline/split", methods=["POST"])
def pipeline_split():
    """将原始小说正文拆解为标准化框架文本。"""
    print("\n========== [Pipeline Step 1] 开始拆解原始小说 ==========", flush=True)
    data = request.get_json()
    if not data:
        return bad_request("请提供请求数据")

    raw_text = (data.get("text") or "").strip()
    if not raw_text:
        return bad_request("请输入原始小说正文")
    if len(raw_text) < 200:
        return bad_request("原始小说内容过短，请至少提供 200 字以上正文")

    try:
        splitter_mod = get_splitter_module()
        preset = splitter_mod.API_PRESETS.get("volcengine")
        if not preset:
            return bad_request("无效的拆解模型预设")

        config = splitter_mod.SplitConfig(
            api_key=os.getenv(preset["api_key_env"], "").strip() or str(preset.get("default_api_key", "")).strip(),
            base_url=preset["url"],
            model=preset["model"],
            temperature=float(preset.get("temperature", 0.2)),
            max_tokens=int(preset.get("max_tokens", 4000)),
        )
        result_text = splitter_mod.generate_split_result(
            config,
            raw_text,
            use_openai_lib=False,
        )

        hook_tags = splitter_mod.load_hook_tags()
        final_tags = []
        if hook_tags:
            selected_hook_tags = splitter_mod.retrieve_relevant_hook_tags(
                result_text,
                hook_tags,
                top_k=splitter_mod.HOOK_TAG_RETRIEVAL_TOP_K,
            )
            calibrated_tags, ai_tags, _ = splitter_mod.calibrate_hook_tags(
                result_text,
                selected_hook_tags,
                hook_tags,
                top_k=min(6, splitter_mod.HOOK_TAG_RETRIEVAL_TOP_K),
            )
            final_tags = [str(tag.get("tag", "")).strip() for tag in calibrated_tags if str(tag.get("tag", "")).strip()]
            result_text = splitter_mod.apply_calibrated_core_tags(result_text, calibrated_tags, ai_tags)

        chapter_count = len(re.findall(r"(?m)^第(\d+)章[:：]?", result_text))
        payload = {
            "split_result": result_text,
            "api_preset": "volcengine",
            "chapter_count": chapter_count,
            "final_tags": final_tags,
        }
        save_snapshot("step0_split", {"input": {"text_preview": raw_text[:500]}, "output": payload})

        print("========== [Pipeline Step 1] 原始小说拆解完成 ==========\n", flush=True)
        return jsonify(payload)
    except Exception as e:
        print(f"[Error] 原始小说拆解失败: {e}", flush=True)
        return jsonify({"error": f"原始小说拆解失败: {str(e)}"}), 500


@app.route("/api/pipeline/write", methods=["POST"])
def pipeline_write():
    """根据最终框架生成完整小说正文。"""
    print("\n========== [Pipeline Step 8] 开始生成小说正文 ==========", flush=True)
    data = request.get_json()

    if not data:
        return bad_request("请提供请求数据")

    framework_text = (data.get("framework_text") or "").strip()
    title = (data.get("title") or "").strip()
    source_text = (data.get("source_text") or "").strip()
    model = "volc" if REWRITE_ENGINE_DIR.exists() else "volcengine"
    enable_polish = bool(data.get("enable_polish", True))

    if not framework_text:
        return bad_request("缺少最终框架文本")
    if len(framework_text) < 120:
        return bad_request("最终框架内容过短，请先生成较完整的新框架")

    try:
        writer_mod = get_writer_module()
        final_title = title or infer_title_from_framework(framework_text)
        output_path = writer_mod.generate_novel(
            outline=framework_text,
            title=final_title,
            model=model,
            input_filename=final_title,
            enable_polish=enable_polish,
            source_text=source_text,
        )
        output_file = Path(output_path)
        novel_text = output_file.read_text(encoding="utf-8") if output_file.exists() else ""
        word_count = writer_mod.count_chars(novel_text) if novel_text else 0

        payload = {
            "title": final_title,
            "model": model,
            "enable_polish": enable_polish,
            "output_path": str(output_file),
            "novel_text": novel_text,
            "word_count": word_count,
        }
        save_snapshot("step9_written_novel", {"input": {"title": final_title, "model": model}, "output": payload})

        print("========== [Pipeline Step 8] 小说正文生成完成 ==========\n", flush=True)
        return jsonify(payload)
    except Exception as e:
        print(f"[Error] 小说正文生成失败: {e}", flush=True)
        return jsonify({"error": f"小说正文生成失败: {str(e)}"}), 500


@app.route("/api/pipeline/write/start", methods=["POST"])
def pipeline_write_start():
    """启动逐章正文生成任务，供前端轮询进度。"""
    print("\n========== [Pipeline Step 8] 启动逐章正文生成任务 ==========", flush=True)
    data = request.get_json()

    if not data:
        return bad_request("请提供请求数据")

    framework_text = (data.get("framework_text") or "").strip()
    title = (data.get("title") or "").strip()
    source_text = (data.get("source_text") or "").strip()
    model = "volc" if REWRITE_ENGINE_DIR.exists() else "volcengine"
    enable_polish = bool(data.get("enable_polish", True))

    if not framework_text:
        return bad_request("缺少最终框架文本")
    if len(framework_text) < 120:
        return bad_request("最终框架内容过短，请先生成较完整的新框架")

    final_title = title or infer_title_from_framework(framework_text)
    job_id = uuid.uuid4().hex
    record = create_write_job_record(job_id, final_title, model, enable_polish)
    record["framework_text"] = framework_text
    record["source_text"] = source_text

    with WRITE_JOBS_LOCK:
        WRITE_JOBS[job_id] = record
        persist_write_job_state(record)

    worker = threading.Thread(
        target=run_write_job,
        args=(job_id, framework_text, final_title, model, enable_polish, source_text),
        daemon=True,
    )
    worker.start()

    return jsonify({
        "job_id": job_id,
        "status": "queued",
        "title": final_title,
        "model": model,
        "enable_polish": enable_polish,
        "chapter_count": record["chapter_count"],
    })


@app.route("/api/pipeline/write/status/<job_id>", methods=["GET"])
def pipeline_write_status(job_id: str):
    """返回逐章正文生成任务状态。"""
    with WRITE_JOBS_LOCK:
        job = WRITE_JOBS.get(job_id)
        if not job:
            return jsonify({"error": "未找到对应的正文生成任务"}), 404
        payload = apply_intro_to_job_payload(job)
        payload.pop("framework_text", None)
        payload.pop("source_text", None)
        payload.pop("fewshot_examples", None)
        return jsonify(payload)


@app.route("/api/pipeline/write/chapter/save", methods=["POST"])
def pipeline_write_chapter_save():
    data = request.get_json()
    if not data:
        return bad_request("请提供请求数据")

    job_id = str(data.get("job_id") or "").strip()
    chapter_no = int(data.get("chapter") or 0)
    text = str(data.get("text") or "")

    if not job_id:
        return bad_request("缺少 job_id")
    if chapter_no <= 0:
        return bad_request("缺少有效章节号")

    with WRITE_JOBS_LOCK:
        job = WRITE_JOBS.get(job_id)
        if not job:
            return jsonify({"error": "未找到对应的正文生成任务"}), 404
        chapter = upsert_job_chapter(job, chapter_no)
        chapter["text"] = text
        chapter["edited"] = True
        chapter["word_count"] = len("".join(text.split()))
        path = persist_chapter_edit(job, chapter)
        job["updated_at"] = time.time()

        return jsonify(
            {
                "job_id": job_id,
                "chapter": chapter_no,
                "saved_text_path": path,
                "saved_at": chapter["saved_at"],
                "word_count": chapter["word_count"],
            }
        )


@app.route("/api/pipeline/write/chapter/regenerate", methods=["POST"])
def pipeline_write_chapter_regenerate():
    data = request.get_json()
    if not data:
        return bad_request("请提供请求数据")

    job_id = str(data.get("job_id") or "").strip()
    chapter_no = int(data.get("chapter") or 0)
    if not job_id:
        return bad_request("缺少 job_id")
    if chapter_no <= 0:
        return bad_request("缺少有效章节号")

    with WRITE_JOBS_LOCK:
        job = WRITE_JOBS.get(job_id)
        if not job:
            return jsonify({"error": "未找到对应的正文生成任务"}), 404
        if chapter_no > int(job.get("chapter_count") or len(job.get("chapters") or []) or 0):
            return bad_request("章节号超出当前生成范围")

    worker = threading.Thread(
        target=run_regenerate_chapter_job,
        args=(job_id, chapter_no),
        daemon=True,
    )
    worker.start()
    return jsonify({"job_id": job_id, "chapter": chapter_no, "status": "running"})


# ========================================
# 兼容旧接口
# ========================================


@app.route("/api/worldview", methods=["POST"])
def generate_worldview():
    """生成世界观设定"""
    data = request.get_json()

    if not data:
        return bad_request("请提供请求数据")

    model = data.get("model", "volcengine")
    prompt_mode = data.get("prompt_mode", "builtin")
    custom_prompt = data.get("custom_prompt", "")
    core_instruction = data.get("core_instruction", "")
    mythology = data.get("mythology", "")
    extra_info = data.get("extra_info", "")

    if prompt_mode == "custom" and len(custom_prompt) > 3000:
        return bad_request("自定义 Prompt 不能超过3000字")
    if len(core_instruction) > 500:
        return bad_request("核心指令不能超过500字")
    if len(mythology) > 500:
        return bad_request("神话体系不能超过500字")
    if len(extra_info) > 500:
        return bad_request("补充信息不能超过500字")

    result = extractor.generate_worldview(
        model=model,
        prompt_mode=prompt_mode,
        custom_prompt=custom_prompt,
        core_instruction=core_instruction,
        mythology=mythology,
        extra_info=extra_info,
    )

    if "error" in result:
        return jsonify(result), 500

    return jsonify(result)


@app.route("/api/character_gen", methods=["POST"])
def generate_characters():
    """生成人物设定"""
    data = request.get_json()

    if not data:
        return bad_request("请提供请求数据")

    model = data.get("model", "volcengine")
    prompt_mode = data.get("prompt_mode", "builtin")
    custom_prompt = data.get("custom_prompt", "")
    genre = data.get("genre", "")
    char_count = data.get("char_count", "")
    worldview = data.get("worldview", "")
    extra_info = data.get("extra_info", "")

    if not genre.strip():
        return bad_request("请填写题材类型")

    if len(genre) > 15:
        return bad_request("题材类型不能超过15字")
    if len(char_count) > 20:
        return bad_request("人设数量不能超过20字")
    if prompt_mode == "custom" and len(custom_prompt) > 3000:
        return bad_request("自定义 Prompt 不能超过3000字")
    if len(worldview) > 500:
        return bad_request("世界观不能超过500字")
    if len(extra_info) > 500:
        return bad_request("补充信息不能超过500字")

    result = extractor.generate_characters(
        model=model,
        prompt_mode=prompt_mode,
        custom_prompt=custom_prompt,
        genre=genre,
        char_count=char_count,
        worldview=worldview,
        extra_info=extra_info,
    )

    if "error" in result:
        return jsonify(result), 500

    return jsonify(result)


@app.route("/api/demo_text", methods=["GET"])
def get_demo_text():
    """返回示例文本"""
    demo_path = BASE_DIR / "data" / "demo_text.txt"
    try:
        with open(demo_path, "r", encoding="utf-8") as f:
            text = f.read()
        return jsonify({"text": text})
    except FileNotFoundError:
        return jsonify({"error": "示例文本文件不存在"}), 404


@app.route("/api/analyze", methods=["POST"])
def analyze_text():
    """兼容旧版人物关系分析接口"""
    data = request.get_json()

    if not data or "text" not in data:
        return bad_request("请提供小说文本")

    text = data["text"].strip()

    if not text:
        return bad_request("文本内容不能为空")

    if len(text) < 50:
        return bad_request("文本内容太短，请提供更多小说内容（至少50个字符）")

    result = extractor.extract_characters(text)

    if "error" in result:
        return jsonify(result), 500

    return jsonify(result)


# ========================================
# 快照与测试接口
# ========================================


@app.route("/api/snapshots", methods=["GET"])
def list_snapshots():
    """列出所有已保存的快照"""
    snapshots = {}
    for f in sorted(SNAPSHOT_DIR.glob("*.json")):
        snapshots[f.stem] = {
            "file": f.name,
            "size": f.stat().st_size,
            "modified": f.stat().st_mtime,
        }
    return jsonify({"snapshot_dir": str(SNAPSHOT_DIR), "snapshots": snapshots})


@app.route("/api/snapshots/<step_name>", methods=["GET"])
def get_snapshot(step_name):
    """获取指定步骤的快照数据"""
    data = load_snapshot(step_name)
    if data is None:
        return jsonify({"error": f"快照 {step_name} 不存在"}), 404
    return jsonify(data)


# ========================================
# 新改编工作流接口（重构版）
# ========================================


@app.route("/api/workflow/analyze_outline", methods=["POST"])
def workflow_analyze_outline():
    """一次请求完成：结构化解析 + 人物关系抽取 + 大纲元信息分析（世界观/频道/题材/核心场景）"""
    print("\n========== [新流程 Step 1] 开始解析+元信息分析 ==========", flush=True)
    data = request.get_json()

    if not data:
        return bad_request("请提供请求数据")

    text = (data.get("text") or "").strip()
    model = data.get("model", "volcengine")

    if not text:
        return bad_request("请输入爆款小说拆解结果")
    if len(text) < 80:
        return bad_request("输入内容过短，请至少提供较完整的爆款小说拆解内容")

    print("[Info] 正在调用大模型进行结构化解析 + 人物关系抽取 + 元信息分析...", flush=True)
    result = extractor.analyze_outline_metadata(text=text, model=model)
    result = merge_outline_analysis_with_fallback(text, result)

    parsed_outline = result.get("parsed_outline", {})
    if "error" in parsed_outline and not parsed_outline.get("raw_text"):
        print(f"[Error] 解析失败: {parsed_outline.get('error')}", flush=True)
        return jsonify({"error": parsed_outline.get("error", "解析失败")}), 500

    save_snapshot("step1_analyze", {
        "input": {"text": text[:500] + "...(truncated)" if len(text) > 500 else text},
        "output": result,
    })

    print("========== [新流程 Step 1] 解析+元信息分析完成 ==========\n", flush=True)
    return jsonify(result)


@app.route("/api/workflow/match_scenes", methods=["POST"])
def workflow_match_scenes():
    """从场景库中匹配与原始核心场景相似的场景（本地计算，不需要LLM）"""
    print("\n========== [新流程] 场景匹配 ==========", flush=True)
    data = request.get_json()

    if not data:
        return bad_request("请提供请求数据")

    original_scene = (data.get("original_scene") or "").strip()
    worldview = (data.get("worldview") or "").strip()
    top_k = data.get("top_k", 10)

    if not original_scene:
        return bad_request("缺少原始核心场景")

    scene_pool = []
    if worldview:
        scene_pool = ANALYSIS_METADATA.get("worldview_scene_mapping", {}).get(worldview, [])
    if not scene_pool:
        scene_pool = ANALYSIS_METADATA.get("all_scenes", [])

    matched = []
    original_chars = set(original_scene)
    for scene_name in scene_pool:
        if scene_name == original_scene:
            continue
        score = 0
        scene_chars = set(scene_name)
        overlap = len(original_chars & scene_chars)
        score += overlap
        for char in original_scene:
            if char in scene_name:
                score += 0.5
        if score > 0:
            matched.append({"name": scene_name, "score": round(score, 1)})

    matched.sort(key=lambda x: x["score"], reverse=True)

    print(f"[Info] 场景匹配完成: 从 {len(scene_pool)} 个场景中匹配到 {len(matched)} 个, 返回前 {top_k} 个", flush=True)
    return jsonify({
        "matched_scenes": matched[:top_k],
        "total_scenes": len(scene_pool),
        "original_scene": original_scene,
        "worldview": worldview,
    })


@app.route("/api/workflow/generate_characters", methods=["POST"])
def workflow_generate_characters():
    """基于用户选择的世界观/题材/场景，AI生成候选人物小传"""
    print("\n========== [新流程] AI生成候选人物小传 ==========", flush=True)
    data = request.get_json()

    if not data:
        return bad_request("请提供请求数据")

    original_characters = (data.get("original_characters") or "").strip()
    worldview = (data.get("worldview") or "").strip()
    genre = (data.get("genre") or "").strip()
    audience = (data.get("audience") or "").strip()
    core_scene = (data.get("core_scene") or "").strip()
    original_outline = (data.get("original_outline") or "").strip()
    model = data.get("model", "volcengine")

    if not original_characters and not original_outline:
        return bad_request("缺少原始人物或大纲信息")

    print(f"[Info] 世界观: {worldview}, 题材: {genre}, 频道: {audience}, 场景: {core_scene}", flush=True)
    print("[Info] 正在调用大模型生成候选人物小传...", flush=True)

    prompt = f"""你是一个专业的小说创作专家。

请基于以下原始人物小传，结合新的世界观、题材和场景设定，生成一套全新的候选人物小传。

要求：
1. 保持原始人物的数量和基本关系结构不变
2. 根据新的世界观（{worldview}）、题材（{genre}）、频道（{audience}）和核心场景（{core_scene}）来重新设计人物的身份、背景、性格特点
3. 每个人物需要包含：姓名、年龄、身份/职业、性格特点、人物小传（3-5句话）
4. 保持人物之间的冲突关系和情感纠葛的基本结构

【原始人物小传】
{original_characters}

【原始大纲参考】
{original_outline[:2000] if original_outline else "无"}

请直接输出新的人物小传文本，不需要 JSON 格式。"""

    try:
        system_prompt = "你是一个专业的小说创作专家，擅长根据不同的世界观和题材设定来创造生动的人物。"
        result = extractor._chat(model=model, system_prompt=system_prompt, user_prompt=prompt)
        new_bios = result if isinstance(result, str) else str(result)

        print("========== [新流程] 候选人物小传生成完成 ==========\n", flush=True)
        return jsonify({
            "character_bios": new_bios,
            "new_characters": new_bios,
            "worldview": worldview,
            "genre": genre,
            "audience": audience,
        })
    except Exception as e:
        print(f"[Error] 候选人物生成失败: {e}", flush=True)
        return jsonify({"error": f"候选人物生成失败: {str(e)}"}), 500


@app.route("/api/workflow/generate_new_outline", methods=["POST"])
def workflow_generate_new_outline():
    """基于用户选择生成新大纲"""
    print("\n========== [新流程 Step 6] 开始生成新大纲 ==========", flush=True)
    data = request.get_json()

    if not data:
        return bad_request("请提供请求数据")

    original_outline_text = (data.get("original_outline") or data.get("original_outline_text") or "").strip()
    parsed_outline = data.get("parsed_outline") or {}
    relationship_data = data.get("relationship_data") or {}
    selected_worldview = data.get("worldview") or data.get("selected_worldview") or ""
    selected_genre = data.get("genre") or data.get("selected_genre") or ""
    target_audience = data.get("audience") or data.get("target_audience") or ""
    selected_scene = data.get("core_scene") or data.get("selected_scene") or ""
    character_result = data.get("character_bios") or data.get("character_result")
    kept_wv = data.get("kept_original_worldview", False)
    kept_genre = data.get("kept_original_genre", False)
    kept_scene = data.get("kept_original_scene", False)
    kept_chars = data.get("kept_original_characters", False)
    all_kept_original = data.get("all_kept_original", False) or (kept_wv and kept_genre and kept_scene and kept_chars)
    model = data.get("model", "volcengine")

    if not original_outline_text:
        return bad_request("缺少原始拆解文本")

    print(f"[Info] 全部保持原样: {all_kept_original}", flush=True)
    print(f"[Info] 世界观: {selected_worldview}, 题材: {selected_genre}, 频道: {target_audience}", flush=True)
    print(f"[Info] 核心场景: {selected_scene}", flush=True)

    result = extractor.generate_new_outline(
        original_outline_text=original_outline_text,
        parsed_outline=parsed_outline,
        relationship_data=relationship_data,
        selected_worldview=selected_worldview,
        selected_genre=selected_genre,
        target_audience=target_audience,
        selected_scene=selected_scene,
        character_result=character_result,
        all_kept_original=all_kept_original,
        model=model,
    )

    if "error" in result:
        print(f"[Error] 生成新大纲失败: {result['error']}", flush=True)
        return jsonify(result), 500

    save_snapshot("step_new_outline", {"output": result})

    print("========== [新流程 Step 6] 新大纲生成完成 ==========\n", flush=True)
    return jsonify(result)


@app.route("/api/workflow/match_hooks", methods=["POST"])
def workflow_match_hooks():
    """独立核心梗匹配接口"""
    print("\n========== [核心梗匹配] 独立匹配请求 ==========", flush=True)
    data = request.get_json()
    if not data:
        return bad_request("请提供请求数据")

    candidate_keywords = data.get("candidate_keywords") or []
    story_summary = data.get("story_summary")
    environment = data.get("environment", "")
    genre = data.get("genre", "")
    worldview = data.get("worldview", "")
    model = data.get("model", "volcengine")

    result = extractor.match_hooks_standalone(
        candidate_keywords=candidate_keywords,
        story_summary=story_summary,
        environment=environment,
        genre=genre,
        worldview=worldview,
        model=model,
    )

    print(f"  [核心梗匹配] 结果: {result.get('final_tags', [])}", flush=True)
    return jsonify(result)


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5002)
