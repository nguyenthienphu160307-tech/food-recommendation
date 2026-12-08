from typing import Dict, Optional
from fastapi import HTTPException, Request, status
import jwt
from app.core.security import decode_jwt_token

GUEST_MAX_FREE_CHAT_TURNS = 3
_guest_chat_usage: Dict[str, int] = {}


def enforce_guest_chat_limit(request: Request) -> Optional[int]:
    """
    Kiểm tra nếu request KHÔNG có Access Token JWT hợp lệ (Guest) thì áp giới hạn 3 lượt chat miễn phí (BR-02).
    """
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header.split(" ", 1)[1].strip()
        if token:
            try:
                payload = decode_jwt_token(token)
                if payload.get("type") == "access" and payload.get("sub"):
                    return None
            except (jwt.PyJWTError, Exception):
                pass

    guest_key = (
        request.headers.get("X-Guest-Id")
        or (request.client.host if request.client else "anonymous")
    )
    used = _guest_chat_usage.get(guest_key, 0)
    if used >= GUEST_MAX_FREE_CHAT_TURNS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "GUEST_CHAT_LIMIT_REACHED",
                "limit": GUEST_MAX_FREE_CHAT_TURNS,
                "message": (
                    f"Bạn đã sử dụng hết {GUEST_MAX_FREE_CHAT_TURNS} lượt hỏi AI miễn phí dành cho Khách. "
                    "Vui lòng đăng nhập hoặc đăng ký tài khoản để tiếp tục sử dụng không giới hạn!"
                ),
                "login_url": "/frontend/login.html",
            },
        )

    _guest_chat_usage[guest_key] = used + 1
    return GUEST_MAX_FREE_CHAT_TURNS - _guest_chat_usage[guest_key]


def reset_guest_chat_usage() -> None:
    _guest_chat_usage.clear()