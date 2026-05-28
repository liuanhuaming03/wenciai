from __future__ import annotations

import os
from typing import Any

import requests
from flask import current_app, request, session


def _config_or_env(name: str, default: str = "") -> str:
    value = current_app.config.get(name)
    if value not in (None, ""):
        return str(value)
    return str(os.getenv(name, default) or default)


def _normalize_user_payload(payload: dict[str, Any]) -> dict[str, str]:
    user_id = str(
        payload.get("user_id")
        or payload.get("userId")
        or payload.get("id")
        or ""
    ).strip()
    nickname = str(
        payload.get("nickname")
        or payload.get("userName")
        or payload.get("name")
        or ""
    ).strip()
    return {"user_id": user_id, "nickname": nickname}


def resolve_current_user() -> dict[str, str]:
    header_user_id = str(request.headers.get("X-User-Id") or "").strip()
    header_nickname = str(request.headers.get("X-User-Nickname") or "").strip()
    if header_user_id:
        return {
            "user_id": header_user_id,
            "nickname": header_nickname or header_user_id,
            "source": "header",
        }

    query_user_id = str(request.args.get("user_id") or "").strip()
    query_nickname = str(request.args.get("nickname") or "").strip()
    if query_user_id:
        return {
            "user_id": query_user_id,
            "nickname": query_nickname or query_user_id,
            "source": "query",
        }

    session_user = session.get("user")
    if isinstance(session_user, dict):
        normalized = _normalize_user_payload(session_user)
        if normalized["user_id"]:
            return {
                "user_id": normalized["user_id"],
                "nickname": normalized["nickname"] or normalized["user_id"],
                "source": "oauth_session",
            }

    mock_user_id = str(current_app.config.get("MOCK_USER_ID") or "").strip()
    mock_nickname = str(current_app.config.get("MOCK_USER_NICKNAME") or "").strip()
    if mock_user_id:
        return {
            "user_id": mock_user_id,
            "nickname": mock_nickname or mock_user_id,
            "source": "mock",
        }

    return {
        "user_id": "anonymous",
        "nickname": "匿名用户",
        "source": "default",
    }


def oauth_callback_login(code: str) -> dict[str, str]:
    oauth_code = str(code or "").strip()
    if not oauth_code:
        raise ValueError("请提供 oauth code")

    token_url = _config_or_env("OAUTH_TOKEN_URL")
    userinfo_url = _config_or_env("OAUTH_USERINFO_URL")
    client_id = _config_or_env("OAUTH_CLIENT_ID")
    client_secret = _config_or_env("OAUTH_CLIENT_SECRET")
    redirect_uri = _config_or_env("OAUTH_REDIRECT_URI")

    token_resp = requests.post(
        token_url,
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "code": oauth_code,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
        timeout=15,
    )
    token_resp.raise_for_status()
    token_payload = token_resp.json() or {}
    access_token = str(token_payload.get("access_token") or "").strip()
    if not access_token:
        raise ValueError("oauth token 响应缺少 access_token")

    userinfo_resp = requests.get(
        userinfo_url,
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=15,
    )
    userinfo_resp.raise_for_status()
    userinfo_payload = userinfo_resp.json() or {}
    normalized = _normalize_user_payload(userinfo_payload)
    if not normalized["user_id"]:
        raise ValueError("oauth 用户信息缺少 user_id")

    session.permanent = True
    session["user"] = {
        "user_id": normalized["user_id"],
        "nickname": normalized["nickname"] or normalized["user_id"],
        "raw": userinfo_payload,
    }
    return {
        "user_id": normalized["user_id"],
        "nickname": normalized["nickname"] or normalized["user_id"],
        "source": "oauth_session",
    }
