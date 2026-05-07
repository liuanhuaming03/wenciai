
from flask import request

def oauth_callback_login():
    return {
        "ok": False,
        "message": "oauth_callback_login is not implemented in this deployment."
    }, 501

def resolve_current_user():
    raw_uid = request.headers.get("X-User-Id")

    try:
        user_id = int(raw_uid)
    except (TypeError, ValueError):
        user_id = 1

    return {
        "user_id": user_id,   # ← 之前是 "id"，改成 "user_id"
        "name": str(user_id),
        "role": "tester"
    }
