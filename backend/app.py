"""
文辞AI 后端 - 纯 API 服务（前后端分离版）

三大模块合并：
  - services/splitter   — 小说拆解
  - services/adapter    — 改编设定与新大纲生成
  - services/writer     — 内容生成（逐章写作）
"""

import json
import logging
import os
import re
import sys
import threading
import time
import uuid
from copy import deepcopy
from datetime import timedelta
from logging.handlers import RotatingFileHandler
from pathlib import Path

import requests as http_requests
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
INTRO_EDIT_DIR = PROJECT_ROOT / "novel-intro-edit"

# 加载根目录 .env 文件（兼容 backend/ 和 wenciai/ 两种启动方式）
for env_path in [PROJECT_ROOT / ".env", BASE_DIR / ".env", PROJECT_ROOT / ".env.local", BASE_DIR / ".env.local"]:
    if env_path.exists():
        load_dotenv(env_path, override=True)
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if INTRO_EDIT_DIR.exists() and str(INTRO_EDIT_DIR) not in sys.path:
    sys.path.insert(0, str(INTRO_EDIT_DIR))

from flask import Flask, current_app, has_app_context, jsonify, redirect, request, session
from flask_cors import CORS

from routes.history_reference import init_history_reference_routes
from routes.trace_viewer import init_trace_viewer_routes
from services.adapter.llm_extractor import LLMExtractor
from services.auth_bridge import oauth_callback_login, resolve_current_user
from services.rag_library import RagLibraryService
from services.reverse_intro import ReverseIntroService
from services.trace_viewer import TraceViewerService
from services.workflow_state import (
    FileWorkflowStateRepository,
    Step1DraftService,
    Step2DraftService,
    Step3DraftService,
    Step4DraftService,
    TaskService,
)
from intro_editor.routes import init_intro_edit_routes

# 本地开发时，Flask 同时提供前端静态文件服务
FRONTEND_DIR = BASE_DIR.parent / "frontend"
app = Flask(__name__,
            static_folder=str(FRONTEND_DIR) if FRONTEND_DIR.exists() else None,
            static_url_path='',
            template_folder=None)
CORS(app, resources={r"/api/*": {"origins": "*"}, r"/auth/*": {"origins": "*"}}, supports_credentials=True)

# ========================================
# OAuth 2.0 看板单点登录配置
# ========================================
app.secret_key = os.getenv("FLASK_SECRET_KEY", "wenciai-dev-secret-key-change-in-production")
app.permanent_session_lifetime = timedelta(minutes=120)

KANBAN_BASE_URL = os.getenv("KANBAN_BASE_URL", "https://manager.tianzhi8888.com")
KANBAN_CLIENT_ID = os.getenv("KANBAN_CLIENT_ID", "wenci")
KANBAN_CLIENT_SECRET = os.getenv("KANBAN_CLIENT_SECRET", "")
KANBAN_REDIRECT_URI = os.getenv("KANBAN_REDIRECT_URI", "")

# 是否启用看板 OAuth 登录（开发环境可设为 false 跳过）
OAUTH_ENABLED = os.getenv("OAUTH_ENABLED", "true").lower() in ("true", "1", "yes")

# 前端地址（OAuth 回调后跳转用；本地开发时 Flask 同时提供前端服务，设为 http://localhost:5002）
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5002")

# 火山引擎 ARK API 配置（默认）
VOLCENGINE_API_KEY = os.getenv("VOLCENGINE_API_KEY", "")
VOLCENGINE_BASE_URL = os.getenv("VOLCENGINE_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3")

ANALYSIS_FILE = BASE_DIR / "output" / "novel_environment_output" / "novel_analysis_merged.json"
WORLDVIEW_OPTIONS = ["现代", "年代", "古代", "未来", "玄幻"]
HISTORY_REFERENCE_RUNS_DIR = PROJECT_ROOT / "novel-splitter" / "runs"
REWRITE_ENGINE_DIR = PROJECT_ROOT / "novel-rewrite-engine"
RAG_REFERENCE_DIR = REWRITE_ENGINE_DIR / "data" / "output" / "generated_novels" / "references"
GENERATION_TRACE_DIR = REWRITE_ENGINE_DIR / "data" / "output" / "generated_novels" / "traces"
RAG_EXPORT_DIR = REWRITE_ENGINE_DIR / "data" / "output" / "rag_exports"
WORKFLOW_STATE_DATA_DIR = BASE_DIR / "output" / "workflow_state"

# 模块路径（合并后使用本地包）
SPLITTER_HOOK_TAGS_PATH = BASE_DIR / "services" / "splitter" / "hook_tags.json"

# 快照保存目录
SNAPSHOT_DIR = BASE_DIR / "tests" / "snapshots"
SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
WRITE_JOB_OUTPUT_DIR = BASE_DIR / "output" / "write_jobs"
WRITE_JOB_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
STEP1_SPLITTER_LOG_PATH = BASE_DIR / "output" / "logs" / "step1-splitter.log"

# LLM 提取器懒加载。无 key 的测试/部署检查不应在导入 app 时失败。
_EXTRACTOR = None
_REVERSE_INTRO_SERVICE = None
_REVERSE_INTRO_RAG_SERVICE = None
_SPLITTER_MODULE = None
_WRITER_MODULE = None
_STEP1_SPLITTER_LOGGER = None
_STEP1_SPLITTER_LOGGER_PATH = None
WRITE_JOBS = {}
WRITE_JOBS_LOCK = threading.Lock()

init_history_reference_routes(app, runs_dir=HISTORY_REFERENCE_RUNS_DIR)
init_trace_viewer_routes(
    app,
    frontend_dir=FRONTEND_DIR,
    project_root=PROJECT_ROOT,
    trace_service=TraceViewerService(GENERATION_TRACE_DIR, RAG_REFERENCE_DIR),
    rag_library_service=RagLibraryService(RAG_EXPORT_DIR),
)


def get_extractor() -> LLMExtractor:
    global _EXTRACTOR
    if _EXTRACTOR is None:
        _EXTRACTOR = LLMExtractor()
    return _EXTRACTOR


def get_reverse_intro_service() -> ReverseIntroService:
    global _REVERSE_INTRO_SERVICE
    if _REVERSE_INTRO_SERVICE is None:
        _REVERSE_INTRO_SERVICE = ReverseIntroService(
            chat=get_extractor()._chat,
            reference_retriever=retrieve_reverse_intro_references,
        )
    return _REVERSE_INTRO_SERVICE


def get_reverse_intro_rag_service() -> RagLibraryService:
    global _REVERSE_INTRO_RAG_SERVICE
    if _REVERSE_INTRO_RAG_SERVICE is None:
        _REVERSE_INTRO_RAG_SERVICE = RagLibraryService(RAG_EXPORT_DIR)
    return _REVERSE_INTRO_RAG_SERVICE


def retrieve_reverse_intro_references(*, intro_text: str, contract: dict, limit: int = 6) -> list[dict]:
    """Lightweight local RAG recall for reverse-intro planning."""
    qdrant_refs = retrieve_reverse_intro_qdrant_references(
        intro_text=intro_text,
        contract=contract,
        limit=limit,
    )
    if qdrant_refs:
        return qdrant_refs

    try:
        lib = get_reverse_intro_rag_service().load()
    except FileNotFoundError:
        return []

    contract_text = "\n".join(
        str(item)
        for value in (contract or {}).values()
        for item in (value if isinstance(value, list) else [value])
    )
    seed_text = f"{intro_text}\n{contract_text}"
    base_terms = [
        "毒舌", "刻薄", "嘴硬", "说话", "后悔", "补偿", "依赖", "救赎",
        "身份秘密", "黑户", "户口", "拐卖", "童养夫", "年龄差", "反转",
        "当众", "羞辱", "玩笑", "深情", "关系转折", "保护",
    ]
    query_terms = [term for term in base_terms if term in seed_text]
    query_terms.extend(["毒舌", "补偿", "身份秘密", "关系反转", "救赎"])
    query_terms = list(dict.fromkeys(query_terms))

    route_bonus = {
        "dialogue": 3.0,
        "conflict": 2.6,
        "emotion": 2.2,
        "progression": 2.0,
        "action": 1.8,
        "hook": 1.5,
    }
    scored: list[tuple[float, dict]] = []
    records = list(lib.get("chunk_records") or []) + list(lib.get("outline_records") or [])
    for record in records:
        meta = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
        document = str(record.get("document") or record.get("preview") or "")
        retrieval_text = str(meta.get("retrieval_text") or "")
        haystack = "\n".join([document, retrieval_text, str(meta.get("title") or ""), str(meta.get("source") or "")])
        if not haystack.strip():
            continue
        score = 0.0
        hits = []
        for term in query_terms:
            if term and term in haystack:
                score += 1.0 + min(haystack.count(term), 3) * 0.25
                hits.append(term)
        route = str(meta.get("snippet_route") or "")
        score += route_bonus.get(route, 0.0)
        if any(term in haystack for term in ["嘴", "说", "眼神", "停顿", "沉默", "动作", "递", "握", "挡"]):
            score += 0.8
        if any(term in haystack for term in ["后悔", "歉", "补偿", "保护", "害怕", "失去"]):
            score += 1.1
        if score <= 0:
            continue
        scored.append(
            (
                score,
                {
                    "id": str(meta.get("chunk_id") or record.get("id") or f"rag_{len(scored) + 1}"),
                    "title": str(meta.get("title") or meta.get("source") or "参考片段"),
                    "route": route or str(meta.get("stage_label") or ""),
                    "reason": "、".join(hits[:4]) or "人物行为一致性参考",
                    "text": re.sub(r"\s+", " ", document).strip()[:500],
                },
            )
        )
    scored.sort(key=lambda item: item[0], reverse=True)
    return [item for _score, item in scored[: max(1, min(int(limit or 6), 10))]]


def retrieve_reverse_intro_qdrant_references(*, intro_text: str, contract: dict, limit: int = 6) -> list[dict]:
    qdrant_url = str(os.getenv("QDRANT_URL", "") or "").strip().rstrip("/")
    if not qdrant_url:
        return []

    contract_text = "\n".join(
        str(item)
        for value in (contract or {}).values()
        for item in (value if isinstance(value, list) else [value])
    )
    seed_text = f"{intro_text}\n{contract_text}"
    base_terms = [
        "毒舌", "刻薄", "嘴硬", "说话", "后悔", "补偿", "依赖", "救赎",
        "身份秘密", "黑户", "户口", "拐卖", "童养夫", "年龄差", "反转",
        "当众", "羞辱", "玩笑", "深情", "关系转折", "保护",
    ]
    query_terms = [term for term in base_terms if term in seed_text]
    query_terms.extend(["毒舌", "补偿", "身份秘密", "关系反转", "救赎"])
    query_terms = list(dict.fromkeys(query_terms))

    headers = {}
    api_key = str(os.getenv("QDRANT_API_KEY", "") or "").strip()
    if api_key:
        headers["api-key"] = api_key

    max_scan = int(os.getenv("REVERSE_INTRO_QDRANT_MAX_SCAN", "1200") or 1200)
    page_limit = min(256, max(32, max_scan))
    scored: list[tuple[float, dict]] = []
    seen_texts: set[str] = set()
    scanned = 0
    offset = None
    while scanned < max_scan:
        payload = {
            "limit": min(page_limit, max_scan - scanned),
            "with_payload": True,
            "with_vector": False,
        }
        if offset is not None:
            payload["offset"] = offset
        try:
            resp = http_requests.post(
                f"{qdrant_url}/collections/tomato_novels/points/scroll",
                json=payload,
                headers=headers,
                timeout=8,
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            print(f"[Warn] 导语定制 Qdrant 召回失败: {exc}", flush=True)
            return []

        result = data.get("result") if isinstance(data, dict) else {}
        points = result.get("points") if isinstance(result, dict) else []
        if not points:
            break
        scanned += len(points)
        for point in points:
            meta = point.get("payload") if isinstance(point.get("payload"), dict) else {}
            document = str(meta.get("_document") or meta.get("document") or meta.get("preview") or "")
            retrieval_text = str(meta.get("retrieval_text") or meta.get("_search_text") or "")
            haystack = "\n".join([document, retrieval_text, str(meta.get("title") or ""), str(meta.get("source") or "")])
            text_key = re.sub(r"\s+", "", document)[:240]
            if not haystack.strip() or text_key in seen_texts:
                continue
            score, hits = score_reverse_intro_reference(haystack, meta, query_terms)
            if score <= 0:
                continue
            seen_texts.add(text_key)
            scored.append(
                (
                    score,
                    {
                        "id": str(meta.get("_record_id") or meta.get("chunk_id") or point.get("id") or f"rag_{len(scored) + 1}"),
                        "title": str(meta.get("title") or meta.get("source") or "参考片段"),
                        "route": str(meta.get("snippet_route") or meta.get("stage_label") or ""),
                        "reason": "、".join(hits[:4]) or "云端 RAG 参考",
                        "text": re.sub(r"\s+", " ", document).strip()[:500],
                    },
                )
            )
        offset = result.get("next_page_offset") if isinstance(result, dict) else None
        if offset is None:
            break

    scored.sort(key=lambda item: item[0], reverse=True)
    return [item for _score, item in scored[: max(1, min(int(limit or 6), 10))]]


def score_reverse_intro_reference(haystack: str, meta: dict, query_terms: list[str]) -> tuple[float, list[str]]:
    route_bonus = {
        "dialogue": 3.0,
        "conflict": 2.6,
        "emotion": 2.2,
        "progression": 2.0,
        "action": 1.8,
        "hook": 1.5,
    }
    score = 0.0
    hits = []
    for term in query_terms:
        if term and term in haystack:
            score += 1.0 + min(haystack.count(term), 3) * 0.25
            hits.append(term)
    route = str(meta.get("snippet_route") or "")
    score += route_bonus.get(route, 0.0)
    if any(term in haystack for term in ["嘴", "说", "眼神", "停顿", "沉默", "动作", "递", "握", "挡"]):
        score += 0.8
    if any(term in haystack for term in ["后悔", "歉", "补偿", "保护", "害怕", "失去"]):
        score += 1.1
    return score, hits


# ========================================
# 前端页面路由（本地开发：Flask 同时提供前端静态文件）
# ========================================

@app.route('/')
def serve_index():
    """提供前端 index.html"""
    if FRONTEND_DIR.exists():
        return app.send_static_file('index.html')
    return "Frontend not found", 404


# ========================================
# OAuth 2.0 登录拦截 & 回调路由
# ========================================

@app.before_request
def check_login():
    """全局登录拦截器：OAuth 未启用时放行所有请求"""
    if not OAUTH_ENABLED:
        return  # OAuth 关闭时不拦截任何请求

    # 测试与本地桥接场景：允许通过 mock/header/query 注入用户身份
    if current_app.config.get("TESTING"):
        return
    if current_app.config.get("MOCK_USER_ID"):
        return
    if request.headers.get("X-User-Id"):
        return
    if request.args.get("user_id"):
        return

    # CORS 预检请求（OPTIONS）必须放行，否则浏览器跨域请求会失败
    if request.method == 'OPTIONS':
        return

    # 精确匹配白名单（不需要登录的页面路径）
    exact_white_list = ['/', '/index.html', '/favicon.ico']
    if request.path in exact_white_list:
        return

    # 前缀匹配白名单（OAuth 回调、静态资源等）
    prefix_white_list = ['/auth/callback', '/auth/mock_login', '/auth/status',
                         '/mock/client/callback',
                         '/css/', '/js/', '/assets/']
    for path in prefix_white_list:
        if request.path.startswith(path):
            return

    # 公开接口白名单（不需要登录即可访问的 API）
    public_api_list = ['/api/workflow/metadata', '/api/demo_text', '/api/demo_split_result', '/api/me', '/api/user/logout']
    for path in public_api_list:
        if request.path == path:
            return

    # 对 /api/ 请求：未登录返回 401 JSON
    if request.path.startswith('/api/'):
        user = resolve_current_user()
        if not user:
            return jsonify({
                "error": "未登录，请先通过看板授权登录",
                "login_required": True,
                "authorize_url": (
                    f"{KANBAN_BASE_URL}/oauth/authorize"
                    f"?clientId={KANBAN_CLIENT_ID}"
                    f"&redirectUri={KANBAN_REDIRECT_URI}"
                ),
            }), 401


def _handle_oauth_callback():
    """OAuth 回调核心逻辑：用 code 换取 accessToken，再获取用户信息，存入 Session"""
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

        # 3. 存入 Flask Session（同时保存 access_token 用于后续验证）
        session.permanent = True
        session['user'] = user_info
        session['access_token'] = access_token

        # 4. 跳转回前端首页，同时把用户信息带回 URL query param
        #    确保 iframe 内后续 AJAX 请求都能通过 appendUserQuery 识别身份
        user_id = str(user_info.get("userId") or user_info.get("user_id") or "").strip()
        nickname = str(user_info.get("userName") or user_info.get("nickname") or "").strip()
        redirect_url = FRONTEND_URL
        if user_id:
            sep = "?" if "?" not in redirect_url else "&"
            redirect_url = f"{redirect_url}{sep}user_id={user_id}&nickname={nickname}"
        return redirect(redirect_url)

    except http_requests.exceptions.Timeout:
        print("[OAuth] 请求看板超时", flush=True)
        return jsonify({"error": "请求看板系统超时，请稍后重试"}), 504
    except Exception as e:
        print(f"[OAuth] 系统对接异常: {e}", flush=True)
        return jsonify({"error": f"系统对接异常: {str(e)}"}), 500


def validate_kanban_session() -> bool:
    """用保存的 access_token 向看板验证会话是否仍然有效。无效时清除本地 session。"""
    access_token = session.get('access_token')
    if not access_token:
        print("[OAuth] validate: 无 access_token，跳过验证", flush=True)
        return True  # 没有 token 时跳过验证（兼容旧 session）
    try:
        resp = http_requests.get(
            f"{KANBAN_BASE_URL}/oauth/userinfo",
            params={"accessToken": access_token},
            timeout=10,
        ).json()
        print(f"[OAuth] validate: 看板返回 {resp}", flush=True)
        if resp.get('code') == 0 and resp.get('data'):
            print("[OAuth] validate: token 仍有效", flush=True)
            return True
        # 看板返回 token 无效或用户不存在
        print("[OAuth] validate: 看板报告 token 失效，清除本地 session", flush=True)
        session.clear()
        return False
    except Exception as e:
        # 网络异常时保守处理：保留本地 session，避免频繁断线导致反复登录
        print(f"[OAuth] validate: 异常 {e}", flush=True)
        return True


@app.route('/auth/callback')
def auth_callback():
    """OAuth 回调路由（标准路径）"""
    return _handle_oauth_callback()


@app.route('/mock/client/callback')
def mock_client_callback():
    """OAuth 回调路由（看板注册的回调路径，兼容本地测试）"""
    return _handle_oauth_callback()


@app.route('/auth/status')
def auth_status():
    """检查当前登录状态（前端可用来判断是否已登录）"""
    user = resolve_current_user()
    # 仅当用户来源为真实渠道（query/header/session/mock）时才视为已登录
    valid_sources = {"query", "header", "session", "mock", "oauth_session"}
    is_logged_in = user and user.get("source") in valid_sources and user.get("user_id") != "anonymous"
    if is_logged_in and user.get("source") == "session":
        # 独立 OAuth 模式下，额外向看板验证 access_token 是否仍然有效
        if not validate_kanban_session():
            return jsonify({"logged_in": False, "oauth_enabled": OAUTH_ENABLED})
    if is_logged_in:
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
    return redirect(FRONTEND_URL)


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
        from services.rewrite_engine import bridge as mod
        _WRITER_MODULE = mod
    return _WRITER_MODULE


def get_step1_splitter_logger():
    """Get the dedicated step1 splitter file logger."""
    global _STEP1_SPLITTER_LOGGER, _STEP1_SPLITTER_LOGGER_PATH
    configured_path = Path(app.config.get("STEP1_SPLITTER_LOG_PATH") or STEP1_SPLITTER_LOG_PATH)
    if _STEP1_SPLITTER_LOGGER is not None and _STEP1_SPLITTER_LOGGER_PATH == configured_path:
        return _STEP1_SPLITTER_LOGGER

    configured_path.parent.mkdir(parents=True, exist_ok=True)
    logger_name = f"wenciai.step1_splitter.{configured_path}"
    logger = logging.getLogger(logger_name)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.handlers.clear()

    handler = RotatingFileHandler(
        configured_path,
        maxBytes=2 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)

    _STEP1_SPLITTER_LOGGER = logger
    _STEP1_SPLITTER_LOGGER_PATH = configured_path
    return logger


def log_step1_splitter_run(
    *,
    task_id: str,
    user: dict[str, str],
    success: bool,
    error: str = "",
    stats: dict | None = None,
    api_preset: str = "",
    model: str = "",
    chapter_count: int = 0,
    input_chars: int = 0,
) -> None:
    """Write one structured step1 splitter log line."""
    payload = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
        "task_id": task_id,
        "user_id": str(user.get("user_id") or "").strip(),
        "nickname": str(user.get("nickname") or "").strip(),
        "user_source": str(user.get("source") or "").strip(),
        "success": bool(success),
        "error": str(error or "").strip(),
        "api_preset": str(api_preset or "").strip(),
        "model": str(model or "").strip(),
        "chapter_count": int(chapter_count or 0),
        "input_chars": int(input_chars or 0),
    }
    if stats:
        payload.update(stats)
    get_step1_splitter_logger().info(json.dumps(payload, ensure_ascii=False))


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
    backend_type = str(
        current_app.config.get("WORKFLOW_STATE_BACKEND")
        or os.getenv("WORKFLOW_STATE_BACKEND")
        or "file"
    ).strip().lower()

    if backend_type == "mysql":
        try:
            from services.workflow_state.mysql_repository import MysqlWorkflowStateRepository
        except ModuleNotFoundError as exc:
            raise RuntimeError(
                "MySQL 工作流状态后端初始化失败，请先安装 sqlalchemy 依赖。"
            ) from exc
        return MysqlWorkflowStateRepository()

    base_dir = current_app.config.get("WORKFLOW_STATE_DATA_DIR", WORKFLOW_STATE_DATA_DIR)
    return FileWorkflowStateRepository(base_dir)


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


def resolve_current_user() -> dict[str, str]:
    """多源用户解析：iframe query param > header > OAuth session > mock > anonymous"""
    # 1. iframe query param 模式（最高优先级）
    user_id = request.args.get("user_id")
    nickname = request.args.get("nickname")
    if user_id:
        return {"user_id": str(user_id), "nickname": nickname or str(user_id), "source": "query"}

    # 2. header 模式
    user_id = request.headers.get("X-User-Id")
    nickname = request.headers.get("X-User-Nickname")
    if user_id:
        return {"user_id": str(user_id), "nickname": nickname or str(user_id), "source": "header"}

    # 3. OAuth session 模式
    user = session.get("user")
    if user:
        return {
            "user_id": str(user.get("userId") or user.get("user_id") or ""),
            "nickname": user.get("userName") or user.get("nickname") or user.get("loginName") or "用户",
            "source": "session",
        }

    # 4. Mock / 开发模式
    if not OAUTH_ENABLED or current_app.config.get("TESTING"):
        mock_id = str(current_app.config.get("MOCK_USER_ID") or "999")
        mock_name = str(current_app.config.get("MOCK_USER_NICKNAME") or "LocalDev")
        return {"user_id": mock_id, "nickname": mock_name, "source": "mock"}

    # 兜底：返回 anonymous，避免 before_request 误拦截导致前端初始化中断
    return {"user_id": "anonymous", "nickname": "匿名用户", "source": "default"}


def get_current_user_payload() -> dict:
    user = resolve_current_user()
    if user:
        return user
    # 兜底：开发模式返回默认 mock
    return {"user_id": "999", "nickname": "LocalDev", "source": "mock"}


def is_mysql_workflow_backend() -> bool:
    backend_value = os.getenv("WORKFLOW_STATE_BACKEND")
    if has_app_context():
        backend_value = current_app.config.get("WORKFLOW_STATE_BACKEND") or backend_value

    backend_type = str(backend_value or "file").strip().lower()
    return backend_type == "mysql"


def _map_job_status(status: str) -> str:
    mapping = {
        "queued": "init",
        "running": "processing",
        "completed": "completed",
        "error": "failed",
        "canceled": "failed",
        "stopped": "failed",
    }
    return mapping.get(str(status or "").strip(), "processing")


def _map_chapter_status(status: str) -> str:
    mapping = {
        "pending": "init",
        "generating": "processing",
        "completed": "completed",
        "edited": "completed",
    }
    return mapping.get(str(status or "").strip(), "processing")


def _map_db_job_status_to_runtime(status: str) -> str:
    mapping = {
        "init": "queued",
        "processing": "running",
        "completed": "completed",
        "failed": "error",
    }
    return mapping.get(str(status or "").strip(), "running")


def _map_db_chapter_status_to_runtime(status: str) -> str:
    mapping = {
        "init": "pending",
        "processing": "generating",
        "completed": "completed",
        "failed": "pending",
    }
    return mapping.get(str(status or "").strip(), "pending")


def load_write_job_state(job_id: str) -> dict | None:
    target = WRITE_JOB_OUTPUT_DIR / str(job_id or "").strip() / "job_state.json"
    if not target.exists():
        return None
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"[Warn] 读取 job_state 失败 {job_id}: {exc}", flush=True)
        return None


def restore_write_job_from_state(job_id: str) -> dict | None:
    payload = load_write_job_state(job_id)
    if not payload:
        return None
    restored = deepcopy(payload)
    restored["job_id"] = str(restored.get("job_id") or job_id)
    restored["task_id"] = str(restored.get("task_id") or "")
    restored["user_id"] = str(restored.get("user_id") or "")
    restored["nickname"] = str(restored.get("nickname") or "")
    restored["title"] = str(restored.get("title") or "未命名任务")
    restored["model"] = str(restored.get("model") or "volc")
    restored["enable_polish"] = bool(restored.get("enable_polish", True))
    restored["framework_text"] = str(restored.get("framework_text") or "")
    restored["chapter_plan"] = list(restored.get("chapter_plan") or [])
    restored["blueprint"] = {}
    restored["chapters"] = list(restored.get("chapters") or [])
    restored["chapter_count"] = int(restored.get("chapter_count") or len(restored["chapter_plan"]) or len(restored["chapters"]) or 10)
    restored["completed_chapters"] = int(restored.get("completed_chapters") or 0)
    restored["status"] = str(restored.get("status") or "queued")
    restored["current_stage"] = str(restored.get("current_stage") or "")
    restored["error"] = str(restored.get("error") or "")
    restored["word_count"] = int(restored.get("word_count") or 0)
    restored["novel_text"] = str(restored.get("novel_text") or "")
    restored["output_path"] = str(restored.get("output_path") or "")
    restored["job_dir"] = str(restored.get("job_dir") or (WRITE_JOB_OUTPUT_DIR / restored["job_id"]))
    restored["chapters"].sort(key=lambda item: int(item.get("chapter", 0) or 0))
    restored["chapter_plan"].sort(key=lambda item: int(item.get("chapter", 0) or 0))
    return restored


def restore_write_job_from_mysql(job_id: str) -> dict | None:
    if not is_mysql_workflow_backend():
        return None

    from backend.db.session import SessionLocal
    from backend.repositories.step2_task_adapt_repository import Step2TaskAdaptRepository
    from backend.repositories.step3_task_chapter_repository import Step3TaskChapterRepository
    from backend.repositories.step3_task_write_job_repository import Step3TaskWriteJobRepository
    from backend.repositories.task_repository import TaskRepository
    from backend.repositories.user_account_repository import UserAccountRepository

    with SessionLocal() as db:
        write_job_repo = Step3TaskWriteJobRepository(db)
        task_repo = TaskRepository(db)
        user_repo = UserAccountRepository(db)
        step2_repo = Step2TaskAdaptRepository(db)
        chapter_repo = Step3TaskChapterRepository(db)

        write_job = write_job_repo.get_by_id(str(job_id or "").strip())
        if not write_job:
            return None

        task = task_repo.get_by_id(int(write_job.task_id))
        if not task:
            return None

        user = user_repo.get_by_id(int(write_job.user_id)) if write_job.user_id else None
        step2 = step2_repo.get_by_task_id(int(task.id))
        chapters = chapter_repo.list_by_task_id(int(task.id))

        framework_text = str(write_job.framework_text or "")
        if not framework_text and step2:
            framework_text = (
                step2.output_outline_text
                or step2.new_outline_draft_text
                or step2.input_outline_text
                or ""
            )
        chapter_plan = deepcopy(write_job.chapter_plan_json or [])

        state_payload = None
        if not framework_text or not chapter_plan:
            state_payload = load_write_job_state(job_id) or {}
            if not framework_text:
                framework_text = str(state_payload.get("framework_text") or "").strip()
            if not chapter_plan:
                chapter_plan = deepcopy(state_payload.get("chapter_plan") or [])

        restored = create_write_job_record(
            str(write_job.id),
            str(write_job.title or task.title or "未命名任务"),
            str(write_job.model_name or "volc"),
            bool(write_job.enable_polish),
            task_id=str(task.task_no or ""),
            user_id=str(user.user_id if user else ""),
            nickname=str(user.nickname if user and user.nickname else user.user_id if user else ""),
        )
        restored["status"] = _map_db_job_status_to_runtime(str(write_job.status or ""))
        restored["current_stage"] = str(write_job.current_stage or "")
        restored["current_chapter"] = write_job.current_chapter
        restored["chapter_count"] = int(write_job.chapter_count or len(chapters) or 10)
        restored["completed_chapters"] = int(write_job.completed_chapters or 0)
        restored["framework_text"] = framework_text
        restored["chapter_plan"] = chapter_plan
        restored["blueprint"] = {}
        restored["output_path"] = str(write_job.output_path or "")
        restored["novel_text"] = str(write_job.novel_text or "")
        restored["word_count"] = int(write_job.word_count or 0)
        restored["error"] = str(write_job.error_message or "")

        for entity in chapters:
            chapter_no = int(entity.chapter_no or 0)
            if chapter_no <= 0:
                continue
            chapter = upsert_job_chapter(restored, chapter_no)
            chapter["status"] = _map_db_chapter_status_to_runtime(str(entity.status or ""))
            chapter["plot"] = str(entity.plot or "")
            chapter["emotion"] = str(entity.emotion or "")
            chapter["hook"] = str(entity.hook or "")
            chapter["text"] = str(entity.user_final_text or entity.ai_draft_text or "")
            chapter["generated_text"] = str(entity.ai_draft_text or entity.user_final_text or "")
            chapter["word_count"] = int(entity.word_count_final or entity.word_count_ai or 0)
            chapter["summary"] = entity.summary_json or {}
            chapter["scene_card"] = entity.scene_card_json or {}
            chapter["reference"] = {}
            chapter["edited"] = bool(entity.user_final_text)
            if not restored["chapter_plan"]:
                restored["chapter_plan"].append(
                    {
                        "chapter": chapter_no,
                        "plot": chapter["plot"],
                        "emotion": chapter["emotion"],
                        "hook": chapter["hook"],
                    }
                )

        restored["chapter_plan"].sort(key=lambda item: int(item.get("chapter", 0) or 0))

        if (
            framework_text and framework_text != str(write_job.framework_text or "")
        ) or (
            chapter_plan and not (write_job.chapter_plan_json or [])
        ):
            write_job.framework_text = framework_text or None
            write_job.blueprint_json = {}
            write_job.chapter_plan_json = deepcopy(chapter_plan or [])
            write_job_repo.save(write_job)
            db.commit()
        return restored


def get_or_restore_write_job(job_id: str) -> dict | None:
    with WRITE_JOBS_LOCK:
        job = WRITE_JOBS.get(job_id)
        if job:
            return job

    restored = None
    try:
        restored = restore_write_job_from_mysql(job_id)
    except Exception as exc:
        print(f"[Warn] 从 MySQL 恢复写作任务失败 {job_id}: {exc}", flush=True)
    if not restored:
        restored = restore_write_job_from_state(job_id)
    if not restored:
        return None

    with WRITE_JOBS_LOCK:
        existing = WRITE_JOBS.get(job_id)
        if existing:
            return existing
        WRITE_JOBS[job_id] = restored
        persist_write_job_state(restored)
        return restored


def get_live_write_job(job_id: str) -> dict | None:
    get_or_restore_write_job(job_id)
    with WRITE_JOBS_LOCK:
        return WRITE_JOBS.get(job_id)


def persist_write_job_snapshot(job: dict) -> None:
    if not is_mysql_workflow_backend():
        return

    from backend.db.session import SessionLocal
    from backend.models.step3_task_chapter import Step3TaskChapter
    from backend.repositories.step3_task_chapter_repository import Step3TaskChapterRepository
    from backend.repositories.step3_task_chapter_version_repository import Step3TaskChapterVersionRepository
    from backend.repositories.step3_task_write_job_repository import Step3TaskWriteJobRepository
    from backend.repositories.task_repository import TaskRepository
    from backend.repositories.user_account_repository import UserAccountRepository

    external_task_id = str(job.get("task_id") or "").strip()
    public_user_id = str(job.get("user_id") or "").strip()
    if not external_task_id or not public_user_id:
        return

    with SessionLocal() as db:
        user_repo = UserAccountRepository(db)
        task_repo = TaskRepository(db)
        write_job_repo = Step3TaskWriteJobRepository(db)
        chapter_repo = Step3TaskChapterRepository(db)
        version_repo = Step3TaskChapterVersionRepository(db)

        user = user_repo.get_or_create(
            user_id=public_user_id,
            nickname=str(job.get("nickname") or public_user_id),
        )
        task = task_repo.get_by_task_no(external_task_id)
        if not task:
            task = task_repo.create(
                task_no=external_task_id,
                user_id=user.id,
                title=str(job.get("title") or "未命名任务").strip() or "未命名任务",
                task_status="init",
            )

        write_job = write_job_repo.get_by_id(str(job["job_id"]))
        if not write_job:
            write_job = write_job_repo.create(
                id=str(job["job_id"]),
                task_id=task.id,
                user_id=user.id,
                title=str(job.get("title") or task.title or "未命名任务").strip() or "未命名任务",
                model_name=str(job.get("model") or ""),
                enable_polish=1 if job.get("enable_polish") else 0,
                status=_map_job_status(str(job.get("status") or "")),
                current_stage=str(job.get("current_stage") or ""),
                current_chapter=job.get("current_chapter"),
                chapter_count=int(job.get("chapter_count") or 0),
                completed_chapters=int(job.get("completed_chapters") or 0),
                framework_text=str(job.get("framework_text") or ""),
                blueprint_json={},
                chapter_plan_json=deepcopy(job.get("chapter_plan") or []),
                output_path=str(job.get("output_path") or ""),
                novel_text=str(job.get("novel_text") or ""),
                word_count=int(job.get("word_count") or 0),
                error_message=str(job.get("error") or ""),
            )
        else:
            write_job.task_id = task.id
            write_job.user_id = user.id
            write_job.title = str(job.get("title") or write_job.title or "未命名任务").strip() or "未命名任务"
            write_job.model_name = str(job.get("model") or write_job.model_name or "")
            write_job.enable_polish = 1 if job.get("enable_polish") else 0
            write_job.status = _map_job_status(str(job.get("status") or ""))
            write_job.current_stage = str(job.get("current_stage") or "")
            write_job.current_chapter = job.get("current_chapter")
            write_job.chapter_count = int(job.get("chapter_count") or 0)
            write_job.completed_chapters = int(job.get("completed_chapters") or 0)
            write_job.framework_text = str(job.get("framework_text") or "")
            write_job.blueprint_json = {}
            write_job.chapter_plan_json = deepcopy(job.get("chapter_plan") or [])
            write_job.output_path = str(job.get("output_path") or "")
            write_job.novel_text = str(job.get("novel_text") or "")
            write_job.word_count = int(job.get("word_count") or 0)
            write_job.error_message = str(job.get("error") or "")
            write_job_repo.save(write_job)

        task.current_step = "step3"
        task.current_step_status = _map_job_status(str(job.get("status") or ""))
        task.step3_status = _map_job_status(str(job.get("status") or ""))
        task.task_status = _map_job_status(str(job.get("status") or "")) if write_job.status in {"completed", "failed"} else "processing"
        task.title = write_job.title or task.title
        task.last_summary = str(job.get("current_stage") or "")[:500] or task.last_summary
        task_repo.save(task)

        chapters = job.get("chapters") or []
        for chapter_data in chapters:
            chapter_no = int(chapter_data.get("chapter", 0) or 0)
            if chapter_no <= 0:
                continue
            chapter = chapter_repo.get_by_task_and_no(task.id, chapter_no)
            if not chapter:
                chapter = chapter_repo.create(
                    task_id=task.id,
                    step3_task_write_job_id=write_job.id,
                    chapter_no=chapter_no,
                    chapter_title=None,
                    plot=str(chapter_data.get("plot") or ""),
                    emotion=str(chapter_data.get("emotion") or ""),
                    hook=str(chapter_data.get("hook") or ""),
                    status=_map_chapter_status(str(chapter_data.get("status") or "")),
                    budget=int(chapter_data.get("budget") or 0),
                    ai_draft_text=str(chapter_data.get("text") or ""),
                    user_final_text=None,
                    summary_json=chapter_data.get("summary") or {},
                    scene_card_json=None,
                    word_count_ai=int(chapter_data.get("word_count") or 0),
                    word_count_final=None,
                )
            else:
                chapter.step3_task_write_job_id = write_job.id
                chapter.plot = str(chapter_data.get("plot") or "")
                chapter.emotion = str(chapter_data.get("emotion") or "")
                chapter.hook = str(chapter_data.get("hook") or "")
                chapter.status = _map_chapter_status(str(chapter_data.get("status") or ""))
                chapter.budget = int(chapter_data.get("budget") or 0)
                chapter.ai_draft_text = str(chapter_data.get("text") or "")
                chapter.summary_json = chapter_data.get("summary") or {}
                chapter.word_count_ai = int(chapter_data.get("word_count") or 0)
                chapter_repo.save(chapter)

            text = str(chapter_data.get("text") or "")
            if text:
                existing_versions = version_repo.list_by_chapter_id(chapter.id)
                latest_ai_draft = next((v for v in existing_versions if v.version_type == "ai_draft"), None)
                if not latest_ai_draft or latest_ai_draft.content != text:
                    version_repo.create(
                        step3_task_chapter_id=chapter.id,
                        version_type="ai_draft",
                        content=text,
                        operator_user_id=user.id,
                    )

        db.commit()


def create_write_job_record(job_id: str, title: str, model: str, enable_polish: bool, task_id: str = "", user_id: str = "", nickname: str = "") -> dict:
    now = time.time()
    job_dir = WRITE_JOB_OUTPUT_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    return {
        "job_id": job_id,
        "task_id": task_id,
        "user_id": user_id,
        "nickname": nickname,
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
        "chapter_plan": [],
        "outline_sources": [],
        "fewshot_sources": [],
        "fewshot_examples": [],
        "reference_json_path": "",
        "reference_md_path": "",
        "job_dir": str(job_dir),
        "chapters": [],
        "output_path": "",
        "novel_text": "",
        "word_count": 0,
        "error": "",
    }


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


def compose_write_job_novel_text(job: dict) -> str:
    title = str(job.get("title") or "改编新小说").strip() or "改编新小说"
    parts = [title]
    for chapter in sorted(job.get("chapters") or [], key=lambda item: int(item.get("chapter", 0) or 0)):
        chapter_no = int(chapter.get("chapter", 0) or 0)
        text = str(chapter.get("text") or chapter.get("generated_text") or "").strip()
        if chapter_no <= 0 or not text:
            continue
        parts.append(f"第{chapter_no}章\n\n{text}")
    return "\n\n" + "\n\n────────────────────\n\n".join(parts).strip() + "\n"


def persist_completed_write_job_output(job: dict) -> None:
    novel_text = compose_write_job_novel_text(job)
    output_path = get_write_job_dir(job) / "generated_novel.txt"
    output_path.write_text(novel_text, encoding="utf-8")
    writer_mod = get_writer_module()
    job["status"] = "completed"
    job["current_stage"] = "整本正文生成完成"
    job["current_chapter"] = None
    job["output_path"] = str(output_path)
    job["novel_text"] = novel_text
    job["word_count"] = writer_mod.count_chars(novel_text) if hasattr(writer_mod, "count_chars") else len("".join(novel_text.split()))
    job["completed_chapters"] = len([item for item in job.get("chapters", []) if item.get("status") == "completed"])


def _writer_chapter_min(writer_mod) -> int:
    try:
        return int(writer_mod.c("word_count.chapter_min", 800) or 800)
    except Exception:
        return 800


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
        chapter_min = _writer_chapter_min(writer_mod)
        final_title = title or infer_title_from_framework(framework_text)

        def on_progress(event: dict):
            snapshot = None
            with WRITE_JOBS_LOCK:
                job = WRITE_JOBS.get(job_id)
                if not job:
                    return

                job["updated_at"] = time.time()
                event_name = str(event.get("event", "")).strip()

                if event_name == "started":
                    job["status"] = "running"
                    job["current_stage"] = "正在解析新版章节输入"
                    job["title"] = event.get("title", final_title) or final_title
                    job["framework_text"] = framework_text
                    job["source_text"] = source_text
                    persist_write_job_state(job)
                    snapshot = deepcopy(job)
                elif event_name in ("chapter_inputs_ready", "plan_ready"):
                    plan = event.get("plan") or []
                    job["chapter_count"] = int(event.get("chapter_count") or len(plan) or 10)
                    job["chapter_plan"] = plan
                    job["chapters"] = []
                    for index, item in enumerate(plan, start=1):
                        chapter = upsert_job_chapter(job, int(item.get("chapter", 0) or index))
                        chapter["plot"] = str(item.get("plot", "")).strip()
                        chapter["emotion"] = str(item.get("emotion", "")).strip()
                        chapter["hook"] = str(item.get("hook", "")).strip()
                    job["current_stage"] = "章节输入完成，开始逐章写作"
                    persist_write_job_state(job)
                    snapshot = deepcopy(job)
                elif event_name == "chapter_reference_ready":
                    chapter_no = int(event.get("chapter", 0) or 0)
                    chapter = upsert_job_chapter(job, chapter_no)
                    chapter["scene_card"] = event.get("scene_card") or {}
                    chapter["reference"] = event.get("reference") or {}
                    persist_write_job_state(job)
                    snapshot = deepcopy(job)
                elif event_name == "chapter_started":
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
                    snapshot = deepcopy(job)
                elif event_name == "chapter_stage":
                    chapter_no = int(event.get("chapter", 0) or 0)
                    message = str(event.get("message", "") or "").strip()
                    stage = str(event.get("stage", "") or "").strip()
                    if chapter_no:
                        chapter = upsert_job_chapter(job, chapter_no)
                        chapter["status"] = "generating"
                        job["current_chapter"] = chapter_no
                    job["current_stage"] = message or (f"第 {chapter_no} 章：{stage}" if chapter_no else stage or "生成中")
                    persist_write_job_state(job)
                    snapshot = deepcopy(job)
                elif event_name == "engine_log":
                    message = str(event.get("message", "") or "").strip()
                    if message and any(token in message for token in ("重试", "兜底", "错误", "失败", "超时", "timeout", "Timeout")):
                        current = int(job.get("current_chapter", 0) or 0)
                        prefix = f"第 {current} 章：" if current else ""
                        job["current_stage"] = f"{prefix}{message[:160]}"
                        persist_write_job_state(job)
                        snapshot = deepcopy(job)
                elif event_name == "chapter_completed":
                    chapter_no = int(event.get("chapter", 0) or 0)
                    chapter_word_count = int(event.get("word_count", 0) or 0)
                    if chapter_word_count < chapter_min:
                        raise RuntimeError(
                            f"第{chapter_no}章生成结果仅{chapter_word_count}字，低于最低要求{chapter_min}字，已阻止写入完成态"
                        )
                    chapter = upsert_job_chapter(job, chapter_no)
                    chapter["status"] = "completed"
                    chapter["plot"] = str(event.get("plot", "")).strip()
                    chapter["emotion"] = str(event.get("emotion", "")).strip()
                    chapter["hook"] = str(event.get("hook", "")).strip()
                    chapter["generated_text"] = str(event.get("text", "") or "")
                    if not chapter.get("edited"):
                        chapter["text"] = chapter["generated_text"]
                    chapter["word_count"] = chapter_word_count
                    chapter["checkpoint_path"] = str(event.get("checkpoint_path", "") or "")
                    chapter["summary"] = event.get("summary") or {}
                    chapter["scene_card"] = event.get("scene_card") or chapter.get("scene_card") or {}
                    chapter["reference"] = event.get("reference") or chapter.get("reference") or {}
                    job["completed_chapters"] = len([item for item in job["chapters"] if item.get("status") == "completed"])
                    job["current_chapter"] = chapter_no
                    job["current_stage"] = f"已完成第 {chapter_no} 章"
                    persist_write_job_state(job)
                    snapshot = deepcopy(job)
                elif event_name == "completed":
                    job["status"] = "completed"
                    job["current_stage"] = "整本正文生成完成"
                    job["current_chapter"] = None
                    job["output_path"] = str(event.get("output_path", "") or "")
                    job["novel_text"] = str(event.get("novel_text", "") or "")
                    job["word_count"] = int(event.get("word_count", 0) or 0)
                    job["intro_text"] = str(event.get("intro_text", "") or "")
                    job["chapter_plan"] = event.get("plan") or job.get("chapter_plan") or []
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
                    snapshot = deepcopy(job)
            if snapshot:
                try:
                    persist_write_job_snapshot(snapshot)
                except Exception as persist_err:
                    print(f"[Warn] 持久化写作任务快照失败: {persist_err}", flush=True)
        with WRITE_JOBS_LOCK:
            current_job = WRITE_JOBS.get(job_id) or {}
            source_text = source_text or str(current_job.get("source_text", "") or "")

        output_path = writer_mod.generate_novel(
            outline=framework_text,
            title=final_title,
            model=model,
            input_filename=final_title,
            enable_polish=enable_polish,
            source_text=source_text,
            progress_callback=on_progress,
            job_id=job_id,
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
                final_snapshot = deepcopy(job)
            else:
                final_snapshot = None

        if final_snapshot:
            try:
                persist_write_job_snapshot(final_snapshot)
            except Exception as persist_err:
                print(f"[Warn] 持久化写作任务完成快照失败: {persist_err}", flush=True)

        save_snapshot("step9_written_novel", {"job_id": job_id, "title": final_title, "model": model})
        print(f"========== [Pipeline Step 8] 小说正文任务完成: {job_id} ==========\n", flush=True)
    except Exception as e:
        with WRITE_JOBS_LOCK:
            job = WRITE_JOBS.get(job_id)
            if job:
                if str(job.get("status") or "").lower() == "canceled":
                    return
                job["status"] = "error"
                job["error"] = f"小说正文生成失败: {str(e)}"
                job["current_stage"] = "生成失败"
                current_chapter = int(job.get("current_chapter", 0) or 0)
                if current_chapter:
                    chapter = upsert_job_chapter(job, current_chapter)
                    chapter["status"] = "error"
                    chapter["error"] = str(e)
                job["updated_at"] = time.time()
                persist_write_job_state(job)
                error_snapshot = deepcopy(job)
            else:
                error_snapshot = None
        if error_snapshot:
            try:
                persist_write_job_snapshot(error_snapshot)
            except Exception as persist_err:
                print(f"[Warn] 持久化写作任务失败快照失败: {persist_err}", flush=True)
        print(f"[Error] 小说正文任务失败 {job_id}: {e}", flush=True)


def run_regenerate_chapter_job(job_id: str, chapter_no: int, continue_after: bool = True):
    try:
        writer_mod = get_writer_module()
        chapter_min = _writer_chapter_min(writer_mod)
        job = get_live_write_job(job_id)
        with WRITE_JOBS_LOCK:
            if not job:
                raise RuntimeError("未找到对应的正文生成任务")
            framework_text = str(job.get("framework_text") or "").strip()
            if not framework_text:
                raise RuntimeError("缺少任务框架文本，无法单章重生成")
            plan = deepcopy(job.get("chapter_plan") or [])
            chapter_count = int(job.get("chapter_count") or len(plan) or len(job.get("chapters") or []) or 10)
            target = upsert_job_chapter(job, chapter_no)
            target["status"] = "generating"
            target["edited"] = False
            target["saved_text_path"] = ""
            target["saved_at"] = None
            target["text"] = ""
            target["generated_text"] = ""
            for later_no in range(chapter_no + 1, chapter_count + 1):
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

        title = str(job.get("title") or infer_title_from_framework(framework_text))
        model = str(job.get("model") or "volc")
        enable_polish = bool(job.get("enable_polish", True))

        def on_progress(event: dict, active_chapter_no: int):
            job = get_live_write_job(job_id)
            with WRITE_JOBS_LOCK:
                if not job:
                    return
                job["updated_at"] = time.time()
                event_name = str(event.get("event", "")).strip()
                event_chapter = int(event.get("chapter", 0) or 0) or active_chapter_no
                chapter = upsert_job_chapter(job, event_chapter)
                job["current_chapter"] = event_chapter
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
                    job["current_stage"] = f"正在{'重生成' if event_chapter == chapter_no else '继续生成'}第 {event_chapter} 章"
                    persist_write_job_state(job)
                    return
                if event_name == "chapter_completed":
                    chapter_word_count = int(event.get("word_count", 0) or 0)
                    if chapter_word_count < chapter_min:
                        raise RuntimeError(
                            f"第{event_chapter}章重生成结果仅{chapter_word_count}字，低于最低要求{chapter_min}字，已阻止写入完成态"
                        )
                    chapter["status"] = "completed"
                    chapter["plot"] = str(event.get("plot", "")).strip()
                    chapter["emotion"] = str(event.get("emotion", "")).strip()
                    chapter["hook"] = str(event.get("hook", "")).strip()
                    chapter["text"] = str(event.get("text", "") or "")
                    chapter["generated_text"] = chapter["text"]
                    chapter["word_count"] = chapter_word_count
                    chapter["checkpoint_path"] = str(event.get("checkpoint_path", "") or "")
                    chapter["summary"] = event.get("summary") or {}
                    chapter["scene_card"] = event.get("scene_card") or chapter.get("scene_card") or {}
                    chapter["reference"] = event.get("reference") or chapter.get("reference") or {}
                    chapter["edited"] = False
                    chapter["saved_text_path"] = ""
                    chapter["saved_at"] = None
                    job["current_stage"] = f"第 {event_chapter} 章已{'重生成' if event_chapter == chapter_no else '继续生成'}"
                    job["completed_chapters"] = len([item for item in job["chapters"] if item.get("status") == "completed"])
                    persist_write_job_state(job)

        end_chapter_no = chapter_count if continue_after else chapter_no
        for current_no in range(chapter_no, end_chapter_no + 1):
            job = get_live_write_job(job_id)
            with WRITE_JOBS_LOCK:
                if not job:
                    raise RuntimeError("未找到对应的正文生成任务")
                if str(job.get("status") or "").lower() == "canceled":
                    return
                existing_prefix = []
                for prefix_no in range(1, current_no):
                    prefix_chapter = upsert_job_chapter(job, prefix_no)
                    existing_prefix.append(str(prefix_chapter.get("generated_text") or prefix_chapter.get("text") or ""))
                previous_summary = {}
                if current_no > 1:
                    prev = upsert_job_chapter(job, current_no - 1)
                    previous_summary = deepcopy(prev.get("summary") or {})
                active = upsert_job_chapter(job, current_no)
                regenerate_round = int(active.get("regenerate_count", 0) or 0) + (1 if current_no == chapter_no else 0)
                active["status"] = "generating"
                active["edited"] = False
                active["text"] = ""
                active["generated_text"] = ""
                active["word_count"] = 0
                job["status"] = "running"
                job["current_chapter"] = current_no
                job["current_stage"] = f"正在{'重生成' if current_no == chapter_no else '继续生成'}第 {current_no} 章"
                persist_write_job_state(job)

            result = writer_mod.regenerate_chapter(
                outline=framework_text,
                title=title,
                plan=plan,
                chapter_no=current_no,
                previous_summary=previous_summary,
                existing_chapters=existing_prefix,
                model=model,
                enable_polish=enable_polish,
                extra_requirement=(
                    f"这是第{current_no}章第{regenerate_round}次重生成。"
                    "禁止沿用上一版短章的句式、段落顺序和收束位置。"
                    "必须把本章核心冲突完整展开，正文不少于800字，优先写到900字以上。"
                ) if current_no == chapter_no else "",
                progress_callback=lambda event, active_no=current_no: on_progress(event, active_no),
                job_id=job_id,
            )

            job = get_live_write_job(job_id)
            with WRITE_JOBS_LOCK:
                if not job:
                    raise RuntimeError("未找到对应的正文生成任务")
                result_word_count = int(result.get("word_count", 0) or 0)
                if result_word_count < chapter_min:
                    raise RuntimeError(
                        f"第{current_no}章重生成返回结果仅{result_word_count}字，低于最低要求{chapter_min}字"
                    )
                chapter = upsert_job_chapter(job, current_no)
                chapter["status"] = "completed"
                chapter["text"] = str(result.get("text", "") or "")
                chapter["generated_text"] = chapter["text"]
                chapter["word_count"] = result_word_count
                chapter["checkpoint_path"] = str(result.get("checkpoint_path", "") or "")
                chapter["summary"] = result.get("summary") or {}
                chapter["scene_card"] = result.get("scene_card") or {}
                chapter["reference"] = result.get("reference") or {}
                chapter["edited"] = False
                if current_no == chapter_no:
                    chapter["regenerate_count"] = int(chapter.get("regenerate_count", 0) or 0) + 1
                job["current_chapter"] = current_no
                job["current_stage"] = f"第 {current_no} 章已{'重生成' if current_no == chapter_no else '继续生成'}"
                job["status"] = "running"
                job["completed_chapters"] = len([item for item in job["chapters"] if item.get("status") == "completed"])
                persist_write_job_state(job)
                snapshot = deepcopy(job)
            try:
                persist_write_job_snapshot(snapshot)
            except Exception as persist_err:
                print(f"[Warn] 持久化章节续写快照失败: {persist_err}", flush=True)

        job = get_live_write_job(job_id)
        with WRITE_JOBS_LOCK:
            if job and len([item for item in job.get("chapters", []) if item.get("status") == "completed"]) >= int(job.get("chapter_count") or 0):
                persist_completed_write_job_output(job)
                persist_write_job_state(job)
                final_snapshot = deepcopy(job)
            else:
                final_snapshot = None
        if final_snapshot:
            try:
                persist_write_job_snapshot(final_snapshot)
            except Exception as persist_err:
                print(f"[Warn] 持久化续写完成快照失败: {persist_err}", flush=True)
    except Exception as e:
        job = get_live_write_job(job_id)
        with WRITE_JOBS_LOCK:
            if job:
                if str(job.get("status") or "").lower() == "canceled":
                    return
                job["status"] = "error"
                job["error"] = f"章节重生成失败: {str(e)}"
                job["current_stage"] = "章节重生成失败"
                job["updated_at"] = time.time()
                persist_write_job_state(job)
        print(f"[Error] 单章重生成失败 {job_id} / 第{chapter_no}章: {e}", flush=True)


def bad_request(message: str):
    return jsonify({"error": message}), 400


init_intro_edit_routes(
    app,
    get_current_user_payload=get_current_user_payload,
    get_step4_draft_service=get_step4_draft_service,
    bad_request=bad_request,
)


def extract_section_text(text: str, section_title: str) -> str:
    """从标准拆解文本中提取指定章节内容。"""
    if not text:
        return ""
    pattern = rf"【[^】]*{re.escape(section_title)}[^】]*】\s*([\s\S]*?)(?=\n\s*【[^】]+】|$)"
    match = re.search(pattern, text)
    return match.group(1).strip() if match else ""


REQUIRED_SPLIT_SECTION_TITLES = (
    "【一、世界观】",
    "【二、核心梗】",
    "【三、故事背景】",
    "【四、故事梗概】",
    "【五、一句话卖点】",
    "【六、人物关系】",
    "【七、人物小传】",
    "【八、小说大纲】",
)


def inspect_split_result_structure(text: str) -> dict:
    """检查拆解结果是否仍满足第二步 AI改编所依赖的标准结构。"""
    normalized = str(text or "")
    missing_sections = [title for title in REQUIRED_SPLIT_SECTION_TITLES if title not in normalized]
    chapter_count = len(re.findall(r"(?m)^第\s*([1-9][0-9]{0,2})\s*章[:：]?", normalized))
    return {
        "is_valid": not missing_sections and chapter_count >= 10,
        "missing_sections": missing_sections,
        "chapter_count": chapter_count,
    }


def infer_outline_analysis_from_text(text: str, parsed_outline: dict | None = None) -> dict:
    """LLM 元信息分析失败时，从拆解文本中做本地兜底提取。"""
    parsed_outline = parsed_outline or {}
    raw_text = text or parsed_outline.get("raw_text") or ""

    def extract_labeled_value(*labels: str) -> str:
        for label in labels:
            pattern = rf"{re.escape(label)}\s*[:：]\s*(.+)"
            match = re.search(pattern, raw_text)
            if match:
                value = str(match.group(1) or "").strip()
                if value:
                    return value
        return ""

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
    original_genre = extract_labeled_value("【题材】", "题材")
    genre_patterns = [
        r"【?题材】?\s*[:：]\s*([^\n，,；;、]+)",
        r"题材\s*[:：]\s*([^\n，,；;、]+)",
        r"【?核心梗】?\s*[:：]\s*([^\n]+)",
    ]
    if not original_genre:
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

    explicit_audience = extract_labeled_value("【男/女频】", "男/女频", "频道", "目标读者")
    if explicit_audience in {"男频", "女频"}:
        original_audience = explicit_audience
    else:
        full_for_audience = raw_text + "\n" + json.dumps(parsed_outline, ensure_ascii=False)
        original_audience = "女频" if "女频" in full_for_audience else ("男频" if "男频" in full_for_audience else "")

    background = (
        parsed_outline.get("story_summary", {}).get("background", "")
        if isinstance(parsed_outline.get("story_summary"), dict)
        else ""
    )
    original_core_scene = (
        extract_labeled_value("【核心冲突场景】", "核心冲突场景")
        or str(parsed_outline.get("core_conflict_scene") or "").strip()
        or str(parsed_outline.get("scene") or "").strip()
    )
    if not original_core_scene:
        scene_text = extract_section_text(raw_text, "故事背景") or background or parsed_outline.get("environment") or ""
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


def split_adaptation_requirement_text(
    adaptation_requirement: str = "",
    core_hook_requirement: str = "",
    hot_topic_requirement: str = "",
) -> dict:
    raw_adaptation = str(adaptation_requirement or "").strip()
    raw_core = str(core_hook_requirement or "").strip()
    raw_hot = str(hot_topic_requirement or "").strip()

    if raw_core or raw_hot:
        if not raw_adaptation:
            raw_adaptation = "；".join([part for part in [raw_core, raw_hot] if part])
        return {
            "adaptation_requirement": raw_adaptation,
            "core_hook_requirement": raw_core,
            "hot_topic_requirement": raw_hot,
        }

    if not raw_adaptation:
        return {
            "adaptation_requirement": "",
            "core_hook_requirement": "",
            "hot_topic_requirement": "",
        }

    fragments = [frag.strip(" ，,；;。") for frag in re.split(r"[；;\n，,]+", raw_adaptation) if frag.strip(" ，,；;。")]
    core_parts: list[str] = []
    hot_parts: list[str] = []
    unmatched_parts: list[str] = []
    hot_keywords = ("热点", "热搜", "高考", "中考", "直播", "舆论", "短视频", "AI", "彩礼", "养老", "裁员", "世情")
    hot_verbs = ("切入", "融合", "加入", "叠加", "结合", "带入", "蹭")
    core_verbs = ("改成", "改为", "换成", "换为", "改写", "重写", "保留", "变成", "替换")

    for fragment in fragments:
        is_hot = any(keyword in fragment for keyword in hot_keywords) or any(verb in fragment for verb in hot_verbs)
        is_core = any(verb in fragment for verb in core_verbs)
        if is_hot:
            hot_parts.append(fragment)
        if is_core:
            core_parts.append(fragment)
        if not is_hot and not is_core:
            unmatched_parts.append(fragment)

    if not core_parts and unmatched_parts:
        core_parts.extend(unmatched_parts)

    return {
        "adaptation_requirement": raw_adaptation,
        "core_hook_requirement": "；".join(dict.fromkeys(core_parts)),
        "hot_topic_requirement": "；".join(dict.fromkeys(hot_parts)),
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


@app.route("/callback", methods=["GET"])
def oauth_callback():
    code = str(request.args.get("code") or "").strip()
    if not code:
        return bad_request("请提供 oauth code")
    try:
        user = oauth_callback_login(code)
    except ValueError as e:
        return bad_request(str(e))
    except Exception as e:
        return jsonify({"error": f"oauth 回调登录失败: {str(e)}"}), 500
    target = current_app.config.get("OAUTH_SUCCESS_REDIRECT") or "/"
    user_id = str(user.get("user_id") or "").strip()
    nickname = str(user.get("nickname") or "").strip()
    if user_id:
        sep = "?" if "?" not in target else "&"
        target = f"{target}{sep}user_id={user_id}&nickname={nickname}"
    return redirect(target)


@app.route("/api/tasks", methods=["GET"])
def task_list():
    user = get_current_user_payload()
    items = get_task_service().list_tasks(user["user_id"])
    return jsonify({"items": items})


@app.route("/api/workflow/task/create", methods=["POST"])
def workflow_task_create():
    data = request.get_json() or {}
    entry_step = str(data.get("entry_step") or "split").strip() or "split"
    task_id = str(data.get("task_id") or "").strip()
    user = get_current_user_payload()
    if not task_id:
        user_slug = re.sub(r"[^a-zA-Z0-9]", "", str(user.get("user_id") or "")) or "user"
        task_id = f"task_{entry_step}_{user_slug}_{uuid.uuid4().hex[:8]}"
    nickname = str(user.get("nickname") or "").strip()
    entry_step_titles = {
        "split": "AI拆解任务",
        "adapt": "AI改编任务",
        "write": "AI重写任务",
        "intro": "导语优化任务",
        "reverse_intro": "导语定制任务",
    }
    default_title = entry_step_titles.get(entry_step, "文辞AI任务")
    if nickname:
        default_title = f"{nickname} · {default_title}"
    payload = {
        **data,
        "task_id": task_id,
        "task_no": task_id,
        "title": str(data.get("title") or default_title).strip() or default_title,
        "entry_step": entry_step,
        "nickname": nickname,
    }
    try:
        result = get_task_service().create_task(user["user_id"], payload)
    except ValueError as e:
        return bad_request(str(e))
    return jsonify(result)


@app.route("/api/workflow/task/delete", methods=["POST"])
def workflow_task_delete():
    data = request.get_json() or {}
    task_id = str(data.get("task_id") or "").strip()
    if not task_id:
        return bad_request("请提供 task_id")
    user = get_current_user_payload()
    try:
        result = get_task_service().delete_task(user["user_id"], task_id)
    except ValueError as e:
        return bad_request(str(e))
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    return jsonify(result)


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
    split_requirements = split_adaptation_requirement_text(
        adaptation_requirement=data.get("adaptation_requirement") or "",
        core_hook_requirement=data.get("core_hook_requirement") or "",
        hot_topic_requirement=data.get("hot_topic_requirement") or "",
    )
    data = {
        **data,
        "adaptation_requirement": split_requirements["adaptation_requirement"],
        "core_hook_requirement": split_requirements["core_hook_requirement"],
        "hot_topic_requirement": split_requirements["hot_topic_requirement"],
    }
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


@app.route("/api/workflow/metadata", methods=["GET"])
def workflow_metadata():
    """返回世界观 / 题材 / 场景联动元数据。"""
    return jsonify(ANALYSIS_METADATA)


@app.route("/api/reverse-intro/analyze", methods=["POST"])
def reverse_intro_analyze():
    """导语定制模式：从导语样例抽取故事契约。"""
    data = request.get_json() or {}
    intro_text = str(data.get("intro_text") or "").strip()
    model = str(data.get("model") or "volcengine").strip() or "volcengine"

    if len(intro_text) < 40:
        return bad_request("导语内容过短，请至少提供一段完整导语")

    try:
        return jsonify(get_reverse_intro_service().analyze_intro(intro_text, model=model))
    except json.JSONDecodeError as e:
        print(f"[Error] 导语契约解析失败: {e}", flush=True)
        return jsonify({"error": f"导语契约解析失败: {str(e)}"}), 500
    except Exception as e:
        print(f"[Error] 导语契约生成失败: {e}", flush=True)
        return jsonify({"error": f"导语契约生成失败: {str(e)}"}), 500


@app.route("/api/reverse-intro/plan", methods=["POST"])
def reverse_intro_plan():
    """导语定制模式：基于导语契约生成设定与 6/10 章框架。"""
    data = request.get_json() or {}
    intro_text = str(data.get("intro_text") or "").strip()
    contract = data.get("contract") or {}
    model = str(data.get("model") or "volcengine").strip() or "volcengine"
    chapter_count = int(data.get("chapter_count") or 6)

    if len(intro_text) < 40:
        return bad_request("导语内容过短，请至少提供一段完整导语")
    if not isinstance(contract, dict) or not contract:
        return bad_request("请先生成或提供导语契约")
    if chapter_count not in (6, 10):
        return bad_request("章节数仅支持 6 或 10")

    try:
        return jsonify(
            get_reverse_intro_service().generate_plan(
                intro_text=intro_text,
                contract=contract,
                chapter_count=chapter_count,
                model=model,
            )
        )
    except json.JSONDecodeError as e:
        print(f"[Error] 导语框架解析失败: {e}", flush=True)
        return jsonify({"error": f"导语框架解析失败: {str(e)}"}), 500
    except Exception as e:
        print(f"[Error] 导语框架生成失败: {e}", flush=True)
        return jsonify({"error": f"导语框架生成失败: {str(e)}"}), 500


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

    result = get_extractor().parse_and_extract(text=text, model=model)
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

    result = get_extractor().extract_relationships_from_outline(outline_text=outline_text, model=model)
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

    result = get_extractor().replace_environment(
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

    result = get_extractor().generate_environment_characters_bundle(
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

    result = get_extractor().replace_characters_with_constraints(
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

    task_id = str(data.get("task_id") or "").strip()
    user = resolve_current_user()
    api_preset = "volcengine"
    chapter_count = 0

    try:
        splitter_mod = get_splitter_module()
        preset = splitter_mod.API_PRESETS.get(api_preset)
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
        structure_check = inspect_split_result_structure(result_text)
        payload = {
            "split_result": result_text,
            "api_preset": api_preset,
            "chapter_count": chapter_count,
            "final_tags": final_tags,
            "structure_check": structure_check,
        }
        save_snapshot("step0_split", {"input": {"text_preview": raw_text[:500]}, "output": payload})
        log_step1_splitter_run(
            task_id=task_id,
            user=user,
            success=True,
            stats=getattr(splitter_mod, "get_last_split_stats_snapshot", lambda: None)(),
            api_preset=api_preset,
            model=config.model,
            chapter_count=chapter_count,
            input_chars=len("".join(raw_text.split())),
        )

        print("========== [Pipeline Step 1] 原始小说拆解完成 ==========\n", flush=True)
        return jsonify(payload)
    except Exception as e:
        print(f"[Error] 原始小说拆解失败: {e}", flush=True)
        splitter_mod = locals().get("splitter_mod")
        stats_reader = getattr(splitter_mod, "get_last_split_stats_snapshot", lambda: None) if splitter_mod else (lambda: None)
        log_step1_splitter_run(
            task_id=task_id,
            user=user,
            success=False,
            error=str(e),
            stats=stats_reader(),
            api_preset=api_preset,
            model=str(locals().get("config").model) if locals().get("config") else "",
            chapter_count=chapter_count,
            input_chars=len("".join(raw_text.split())),
        )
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
    task_id = str(data.get("task_id") or "").strip()
    default_model = "volc" if REWRITE_ENGINE_DIR.exists() else "volcengine"
    model = str(data.get("model") or default_model).strip() or default_model
    enable_polish = bool(data.get("enable_polish", True))
    user = get_current_user_payload()

    if not framework_text:
        return bad_request("缺少最终框架文本")
    if len(framework_text) < 120:
        return bad_request("最终框架内容过短，请先生成较完整的新框架")

    if not task_id:
        user_slug = re.sub(r"[^a-zA-Z0-9]", "", str(user.get("user_id") or "")) or "user"
        task_id = f"task_write_{user_slug}_{uuid.uuid4().hex[:8]}"

    final_title = title or infer_title_from_framework(framework_text)
    job_id = f"job_{task_id}" if task_id else uuid.uuid4().hex
    record = create_write_job_record(
        job_id,
        final_title,
        model,
        enable_polish,
        task_id=task_id,
        user_id=str(user.get("user_id") or ""),
        nickname=str(user.get("nickname") or ""),
    )
    record["framework_text"] = framework_text
    record["source_text"] = source_text

    with WRITE_JOBS_LOCK:
        WRITE_JOBS[job_id] = record
        persist_write_job_state(record)

    try:
        persist_write_job_snapshot(record)
    except Exception as persist_err:
        print(f"[Warn] 持久化写作任务初始快照失败: {persist_err}", flush=True)

    worker = threading.Thread(
        target=run_write_job,
        args=(job_id, framework_text, final_title, model, enable_polish, source_text),
        daemon=True,
    )
    worker.start()

    return jsonify({
        "job_id": job_id,
        "task_id": task_id,
        "status": "queued",
        "title": final_title,
        "model": model,
        "enable_polish": enable_polish,
        "chapter_count": record["chapter_count"],
    })


def should_expose_write_intro(job: dict) -> bool:
    """Only expose intro text after the full write job is complete."""
    status = str((job or {}).get("status") or "").strip().lower()
    if status in {"completed", "done", "success"}:
        return True
    try:
        chapter_count = int((job or {}).get("chapter_count") or 0)
        completed_chapters = int((job or {}).get("completed_chapters") or 0)
    except (TypeError, ValueError):
        return False
    return chapter_count > 0 and completed_chapters >= chapter_count


@app.route("/api/pipeline/write/status/<job_id>", methods=["GET"])
def pipeline_write_status(job_id: str):
    """返回逐章正文生成任务状态。"""
    job = get_live_write_job(job_id)
    if not job:
        return jsonify({"error": "未找到对应的正文生成任务"}), 404
    with WRITE_JOBS_LOCK:
        job = WRITE_JOBS.get(job_id)
        payload = deepcopy(job)
        payload.pop("framework_text", None)
        payload.pop("source_text", None)
        payload.pop("fewshot_examples", None)
        if not should_expose_write_intro(payload):
            payload["intro_text"] = ""
        return jsonify(payload)


@app.route("/api/pipeline/write/cancel", methods=["POST"])
def pipeline_write_cancel():
    """中断逐章正文生成任务，保留已生成章节。"""
    data = request.get_json(silent=True) or {}
    job_id = str(data.get("job_id") or "").strip()
    if not job_id:
        return bad_request("缺少 job_id")
    job = get_live_write_job(job_id)
    if not job:
        return jsonify({"error": "未找到对应的正文生成任务"}), 404

    canceled_proc = False
    try:
        writer_mod = get_writer_module()
        cancel_func = getattr(writer_mod, "cancel_generation", None)
        if callable(cancel_func):
            canceled_proc = bool(cancel_func(job_id))
    except Exception as exc:
        print(f"[Warn] 中断正文生成子进程失败 {job_id}: {exc}", flush=True)

    with WRITE_JOBS_LOCK:
        job = WRITE_JOBS.get(job_id) or job
        job["status"] = "canceled"
        job["current_stage"] = "已中断"
        job["current_chapter"] = None
        job["updated_at"] = time.time()
        job["error"] = ""
        for chapter in job.get("chapters", []) or []:
            if str(chapter.get("status") or "").lower() == "generating":
                chapter["status"] = "pending"
        job["completed_chapters"] = len([item for item in job.get("chapters", []) if item.get("status") == "completed"])
        WRITE_JOBS[job_id] = job
        persist_write_job_state(job)
        snapshot = deepcopy(job)
    try:
        persist_write_job_snapshot(snapshot)
    except Exception as persist_err:
        print(f"[Warn] 持久化写作任务中断快照失败: {persist_err}", flush=True)

    return jsonify({
        "job_id": job_id,
        "status": "canceled",
        "current_stage": "已中断",
        "canceled_process": canceled_proc,
        "completed_chapters": snapshot.get("completed_chapters", 0),
        "chapter_count": snapshot.get("chapter_count", 0),
        "chapters": snapshot.get("chapters", []),
    })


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

    job = get_live_write_job(job_id)
    if not job:
        return jsonify({"error": "未找到对应的正文生成任务"}), 404
    with WRITE_JOBS_LOCK:
        job = WRITE_JOBS.get(job_id)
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
    continue_after = bool(data.get("continue_after", True))
    if not job_id:
        return bad_request("缺少 job_id")
    if chapter_no <= 0:
        return bad_request("缺少有效章节号")

    job = get_live_write_job(job_id)
    if not job:
        return jsonify({"error": "未找到对应的正文生成任务"}), 404
    with WRITE_JOBS_LOCK:
        job = WRITE_JOBS.get(job_id)
        if chapter_no > int(job.get("chapter_count") or len(job.get("chapters") or []) or 0):
            return bad_request("章节号超出当前生成范围")

    worker = threading.Thread(
        target=run_regenerate_chapter_job,
        args=(job_id, chapter_no, continue_after),
        daemon=True,
    )
    worker.start()
    return jsonify({"job_id": job_id, "chapter": chapter_no, "status": "running", "continue_after": continue_after})


@app.route("/api/pipeline/write/chapter/rewrite_selection", methods=["POST"])
def pipeline_write_chapter_rewrite_selection():
    """AI 改写选中段落（同步调用）"""
    data = request.get_json()
    if not data:
        return bad_request("请提供请求数据")

    job_id = str(data.get("job_id") or "").strip()
    chapter_no = int(data.get("chapter") or 0)
    selected_text = str(data.get("selected_text") or "").strip()
    instruction = str(data.get("instruction") or "").strip()

    if not job_id:
        return bad_request("缺少 job_id")
    if not selected_text:
        return bad_request("缺少选中文本")
    if not instruction:
        return bad_request("缺少修改意见")

    job = get_live_write_job(job_id)
    if not job:
        return jsonify({"error": "未找到对应的正文生成任务"}), 404

    prev_context = str(data.get("prev_context") or "").strip()
    next_context = str(data.get("next_context") or "").strip()

    try:
        system_prompt = (
            "你是一位专业的小说编辑。请严格根据作者的要求，改写下面的小说段落。"
            "只输出改写后的段落本身，不要解释、不要添加前缀。"
            "你必须根据修改要求进行实质性改写，严禁原样返回原文。"
            "严格保留原文的段落结构和换行位置，原文中的换行符在改写后必须保留，禁止将换行替换为空格。"
        )
        user_prompt_parts = []
        if prev_context:
            user_prompt_parts.append(f"【前文】\n{prev_context}")
        user_prompt_parts.append(f"【原文段落】\n{selected_text}")
        if next_context:
            user_prompt_parts.append(f"【后文】\n{next_context}")
        user_prompt_parts.append(f"【修改要求】\n{instruction}")
        # 针对精简/删减类指令追加量化约束，防止模型只做表面修改
        instruction_lower = instruction.lower()
        if any(k in instruction_lower for k in ["精简", "删减", "压缩", "减少", "去掉", "删除"]):
            user_prompt_parts.append(
                "【改写强度】这是删减精简类要求。请大胆删除冗余描写，"
                f"改写后的总字数必须明显少于原文（目标为原文的 50%-70%，原文约 {len(selected_text)} 字）。"
                "保留核心动作和关键信息即可，不要逐句保留原样。"
            )
        user_prompt_parts.append(
            "请仅改写【原文段落】，保持与前文和后文的情节连贯。"
            "只输出改写后的段落本身，不要解释、不要添加前缀。"
            "严禁原样返回原文；原文中的换行符必须保留，禁止将换行替换为空格。"
            "禁止在段落之间添加多余的空行，输出中不允许出现连续的两个或更多换行。"
        )
        user_prompt = "\n\n".join(user_prompt_parts)
        max_tokens = min(2800, max(200, int(len(selected_text) * 3)))
        rewritten = get_extractor()._chat(
            model="volcengine",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            max_tokens=max_tokens,
            temperature=0.95,
        )

        # 防御：若模型未做任何修改，用更高 temperature 重试一次
        if rewritten.strip() == selected_text.strip():
            rewritten = get_extractor()._chat(
                model="volcengine",
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                max_tokens=max_tokens,
                temperature=1.0,
            )

        # 后处理：压缩连续换行，防止模型输出多余的空行
        import re
        rewritten = re.sub(r"\n{2,}", "\n", rewritten)

        return jsonify({"rewritten_text": rewritten, "unchanged": rewritten.strip() == selected_text.strip()})
    except Exception as e:
        return jsonify({"error": str(e) or "改写失败"}), 500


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

    result = get_extractor().generate_worldview(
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

    result = get_extractor().generate_characters(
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
    candidate_paths = [
        BASE_DIR / "data" / "demo" / "demo_text.txt",
        BASE_DIR / "data" / "demo_text.txt",
    ]
    for demo_path in candidate_paths:
        if demo_path.exists():
            with open(demo_path, "r", encoding="utf-8") as f:
                text = f.read()
            return jsonify({"text": text})
    return jsonify({"error": "示例文本文件不存在"}), 404


@app.route("/api/demo_split_result", methods=["GET"])
def get_demo_split_result():
    """返回示例文本对应的预置拆解结果"""
    result_candidates = [
        BASE_DIR / "data" / "demo" / "demo_text_拆解结果.txt",
        PROJECT_ROOT / "novel-splitter" / "output" / "demo_text_拆解结果.txt",
    ]
    relationship_candidates = [
        BASE_DIR / "data" / "demo" / "demo_text_拆解结果.txt.relationship.json",
        PROJECT_ROOT / "novel-splitter" / "output" / "demo_text_拆解结果.txt.relationship.json",
    ]

    result_path = next((path for path in result_candidates if path.exists()), None)
    relationship_path = next((path for path in relationship_candidates if path.exists()), None)

    try:
        if result_path:
            with open(result_path, "r", encoding="utf-8") as f:
                split_result = f.read()
        else:
            snapshot = SNAPSHOT_DIR / "step0_split.json"
            payload = json.loads(snapshot.read_text(encoding="utf-8"))
            split_result = str((payload.get("output") or {}).get("split_result") or "")
    except (FileNotFoundError, TypeError):
        return jsonify({"error": "示例拆解结果文件不存在"}), 404

    relationship_data = {}
    if relationship_path and relationship_path.exists():
        with open(relationship_path, "r", encoding="utf-8") as f:
            relationship_data = json.load(f)
    elif (SNAPSHOT_DIR / "step0_split.json").exists():
        payload = json.loads((SNAPSHOT_DIR / "step0_split.json").read_text(encoding="utf-8"))
        relationship_data = {
            "target_audience": "女频",
            "genre": "豪门恩怨",
            "relationship_data": {"relationship_summary": "示例拆解快照"},
            **(payload.get("output") or {}),
        }

    return jsonify(
        {
            "split_result": split_result,
            "relationship_data": relationship_data.get("relationship_data") or {},
            "target_audience": relationship_data.get("target_audience") or "",
            "genre": relationship_data.get("genre") or "",
        }
    )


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

    result = get_extractor().extract_characters(text)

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
    result = get_extractor().analyze_outline_metadata(text=text, model=model)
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


@app.route("/api/workflow/extract_outline_meta", methods=["POST"])
def workflow_extract_outline_meta():
    """从拆解文本中本地提取元信息，不调用 LLM。用于第二步改编时直接读取拆解后的梗概。"""
    data = request.get_json()
    if not data:
        return bad_request("请提供请求数据")

    text = (data.get("text") or "").strip()
    if not text:
        return bad_request("请输入爆款小说拆解结果")

    # 本地提取大纲元信息（世界观/频道/题材/核心场景）
    outline_analysis = infer_outline_analysis_from_text(text)

    # 本地提取人物小传
    char_text = ""
    char_match = re.search(r"【[六七八]、人物小传】([\s\S]*?)(?=【[七八九]、|$)", text)
    if char_match:
        char_text = char_match[1].strip()

    # 本地提取世界观文本
    worldview_text = extract_section_text(text, "世界观") or ""

    # 构建精简响应，与 analyze_outline 返回格式兼容
    result = {
        "parsed_outline": {
            "worldview": worldview_text,
            "character_biographies": char_text,
            "raw_text": text,
        },
        "relationship_data": {},
        "outline_analysis": outline_analysis,
    }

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
    split_requirements = split_adaptation_requirement_text(
        adaptation_requirement=data.get("adaptation_requirement") or "",
        core_hook_requirement=data.get("core_hook_requirement") or "",
        hot_topic_requirement=data.get("hot_topic_requirement") or "",
    )
    adaptation_requirement = split_requirements["adaptation_requirement"]
    core_hook_requirement = split_requirements["core_hook_requirement"]
    hot_topic_requirement = split_requirements["hot_topic_requirement"]
    original_outline = (data.get("original_outline") or "").strip()
    model = data.get("model", "volcengine")

    if not original_characters and not original_outline:
        return bad_request("缺少原始人物或大纲信息")

    print(f"[Info] 世界观: {worldview}, 题材: {genre}, 频道: {audience}, 场景: {core_scene}", flush=True)
    if adaptation_requirement:
        print(f"[Info] 改编补充要求: {adaptation_requirement}", flush=True)
    if core_hook_requirement:
        print(f"[Info] 核心梗改写要求: {core_hook_requirement}", flush=True)
    if hot_topic_requirement:
        print(f"[Info] 热点融合要求: {hot_topic_requirement}", flush=True)
    print("[Info] 正在调用大模型生成候选人物小传...", flush=True)

    prompt = f"""你是一个专业的小说创作专家。

请基于以下原始人物小传，结合新的世界观、题材和场景设定，生成一套全新的候选人物小传。

要求：
1. 保持原始人物的数量和基本关系结构不变
2. 根据新的世界观（{worldview}）、题材（{genre}）、频道（{audience}）和核心场景（{core_scene}）来重新设计人物的身份、背景、性格特点
3. 每个人物需要包含：姓名、年龄、身份/职业、性格特点、人物小传（3-5句话）
4. 保持人物之间的冲突关系和情感纠葛的基本结构
5. 如果用户补充了核心梗改写要求，必须优先吸收进人物身份设定、能力设定或人物动机中，但不要破坏原故事的情绪结构
6. 如果用户补充了热点融合要求，必须把热点自然落实到冲突来源、社会议题、传播媒介或事件触发机制中，不能只做口头点缀
7. 输出格式必须尽量对齐原始人物小传的纯文本版式，不要改成 Markdown 列表，不要加标题，不要加“新人物小传”“现代职场·女频”之类总标题
8. 每个人物都严格使用下面这种纯文本结构输出：
（人物名）
定位：核心主角 / 核心反派 / 关键女配 / 关键男配 / 正面配角 等
标签：标签1、标签2、标签3
形象：一句话外形或身份形象描述
性格：一句话性格描述
关键经历：一句话关键经历描述
优点：一句话优点概括
缺点：一句话缺点概括
最终结局：一句话结局描述
9. 如果某个人物更适合写“情感变化”，也必须在保持整体纯文本风格前提下输出，不能转成项目符号
10. 禁止输出 `#`、`*`、`-`、`**`、编号列表、Markdown 标题、项目符号

【改编补充要求】
{adaptation_requirement or "无"}

【核心梗改写要求】
{core_hook_requirement or "无"}

【热点融合要求】
{hot_topic_requirement or "无"}

【原始人物小传】
{original_characters}

【原始大纲参考】
{original_outline[:2000] if original_outline else "无"}

请直接输出新的人物小传文本，不需要 JSON 格式；务必保持与原始人物小传相同的纯文本排版风格。"""

    try:
        system_prompt = "你是一个专业的小说创作专家，擅长根据不同的世界观和题材设定来创造生动的人物。"
        result = get_extractor()._chat(model=model, system_prompt=system_prompt, user_prompt=prompt)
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


@app.route("/api/workflow/ai_replace_character_names", methods=["POST"])
def workflow_ai_replace_character_names():
    """AI 智能匹配并一键替换人物姓名"""
    data = request.get_json()
    if not data:
        return bad_request("请提供请求数据")

    target_type = (data.get("target_type") or "generated").strip()
    target_text = (data.get("target_text") or "").strip()
    original_characters = (data.get("original_characters") or "").strip()
    generated_characters = (data.get("generated_characters") or "").strip()
    worldview = (data.get("worldview") or "").strip()
    genre = (data.get("genre") or "").strip()
    audience = (data.get("audience") or "").strip()
    core_scene = (data.get("core_scene") or "").strip()
    adaptation_requirement = (data.get("adaptation_requirement") or "").strip()
    original_outline = (data.get("original_outline") or "").strip()
    model = data.get("model", "volcengine")

    if not target_text:
        return bad_request("缺少待替换的人物小传文本")

    result = get_extractor().smart_replace_character_names(
        target_type=target_type,
        target_text=target_text,
        original_characters=original_characters,
        generated_characters=generated_characters,
        worldview=worldview,
        genre=genre,
        audience=audience,
        core_scene=core_scene,
        adaptation_requirement=adaptation_requirement,
        original_outline=original_outline,
        model=model,
    )

    if "error" in result:
        return jsonify(result), 500

    reserved_labels = {
        "定位",
        "标签",
        "形象",
        "性格",
        "关键经历",
        "优点",
        "缺点",
        "最终结局",
        "情感变化",
        "人物小传",
        "年龄",
        "身份",
        "身份/职业",
        "性格特点",
    }

    sanitized_mappings = []
    for item in result.get("name_mappings") or []:
        if not isinstance(item, dict):
            continue
        old_name = str(item.get("old_name") or "").strip()
        new_name = str(item.get("new_name") or "").strip()
        if not old_name or not new_name:
            continue
        if old_name == new_name:
            continue
        if old_name in reserved_labels or new_name in reserved_labels:
            continue
        sanitized_mappings.append(item)

    result["name_mappings"] = sanitized_mappings
    return jsonify(result)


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
    split_requirements = split_adaptation_requirement_text(
        adaptation_requirement=data.get("adaptation_requirement") or "",
        core_hook_requirement=data.get("core_hook_requirement") or "",
        hot_topic_requirement=data.get("hot_topic_requirement") or "",
    )
    adaptation_requirement = split_requirements["adaptation_requirement"]
    core_hook_requirement = split_requirements["core_hook_requirement"]
    hot_topic_requirement = split_requirements["hot_topic_requirement"]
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
    if adaptation_requirement:
        print(f"[Info] 改编补充要求: {adaptation_requirement}", flush=True)
    if core_hook_requirement:
        print(f"[Info] 核心梗改写要求: {core_hook_requirement}", flush=True)
    if hot_topic_requirement:
        print(f"[Info] 热点融合要求: {hot_topic_requirement}", flush=True)

    result = get_extractor().generate_new_outline(
        original_outline_text=original_outline_text,
        parsed_outline=parsed_outline,
        relationship_data=relationship_data,
        selected_worldview=selected_worldview,
        selected_genre=selected_genre,
        target_audience=target_audience,
        selected_scene=selected_scene,
        adaptation_requirement=adaptation_requirement,
        core_hook_requirement=core_hook_requirement,
        hot_topic_requirement=hot_topic_requirement,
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


# —— RAG 调试：trace 文件 API ——
import glob as _glob

_NRE_TRACES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "novel-rewrite-engine", "outputs", "rag_traces",
)


@app.route("/rag-debug")
def serve_rag_debug_page():
    """RAG 检索链路可视化调试页面"""
    debug_html = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend", "rag_debug.html")
    if os.path.exists(debug_html):
        with open(debug_html, encoding="utf-8") as f:
            return f.read()
    return "<h1>rag_debug.html 未找到</h1>", 404


@app.route("/api/workflow/rag_traces")
def list_rag_traces():
    """列出所有 RAG trace 文件"""
    if not os.path.isdir(_NRE_TRACES_DIR):
        return jsonify({"files": []})
    files = sorted(
        [f for f in os.listdir(_NRE_TRACES_DIR) if f.endswith(".json")],
        reverse=True,
    )[:50]
    return jsonify({"files": files})


@app.route("/api/workflow/rag_trace")
def get_rag_trace():
    """获取单个 RAG trace 文件内容"""
    filename = request.args.get("file", "")
    if not filename or ".." in filename or "/" in filename:
        return jsonify({"error": "invalid filename"}), 400
    path = os.path.join(_NRE_TRACES_DIR, filename)
    if not os.path.exists(path):
        return jsonify({"error": "file not found"}), 404
    with open(path, encoding="utf-8") as f:
        return jsonify(json.loads(f.read()))


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5002)
