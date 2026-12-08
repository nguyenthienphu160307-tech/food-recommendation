from datetime import datetime
from typing import List, Optional
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
import jwt

from app.core.database import get_db
from app.core.security import decode_jwt_token
from app.models.user import RevokedToken, User

oauth2_scheme = HTTPBearer(auto_error=False)


class RoleName:
    """Định nghĩa các hằng số vai trò trong hệ thống."""
    GUEST = "guest"
    USER = "user"
    ADMIN = "admin"


def is_token_revoked(db: Session, token: str) -> bool:
    """Kiểm tra token đã bị thu hồi hay chưa."""
    revoked = db.query(RevokedToken).filter(RevokedToken.token == token).first()
    return revoked is not None


def revoke_token(
    db: Session,
    token: str,
    token_type: str = "access",
    user_id: Optional[int] = None,
    expires_at: Optional[datetime] = None,
) -> None:
    """Thêm token vào danh sách thu hồi khi người dùng đăng xuất."""
    if not is_token_revoked(db, token):
        record = RevokedToken(
            token=token,
            token_type=token_type,
            user_id=user_id,
            expires_at=expires_at,
        )
        db.add(record)
        db.commit()


def get_current_guest_or_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> Optional[User]:
    """Trả về None nếu là Guest, hoặc thực thể User nếu kèm Access Token hợp lệ."""
    if not credentials or not credentials.credentials:
        return None

    token = credentials.credentials
    try:
        payload = decode_jwt_token(token)
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token xác thực không hợp lệ.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if is_token_revoked(db, token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập đã kết thúc. Vui lòng đăng nhập lại.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Loại token không hợp lệ.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Dữ liệu xác thực trong token không hợp lệ.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.query(User).filter(User.id == int(user_id)).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tài khoản không tồn tại trên hệ thống.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if user.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tài khoản của bạn đã bị khóa. Vui lòng liên hệ Quản trị viên để được hỗ trợ.",
        )

    return user


def get_current_user(
    current_user: Optional[User] = Depends(get_current_guest_or_user),
) -> User:
    """Bắt buộc người dùng đã đăng nhập."""
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Vui lòng đăng nhập tài khoản để thực hiện chức năng này.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return current_user


def get_current_admin(
    current_user: User = Depends(get_current_user),
) -> User:
    """Bắt buộc tài khoản sở hữu vai trò Quản trị viên (admin)."""
    roles = [ur.role.name for ur in current_user.user_roles if ur.role]
    if RoleName.ADMIN not in roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Quyền truy cập bị từ chối: Chức năng này chỉ dành cho Quản trị viên.",
        )
    return current_user


def require_roles(allowed_roles: List[str]):
    """Factory dependency kiểm tra quyền truy cập theo danh sách vai trò."""
    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        user_roles = [ur.role.name for ur in current_user.user_roles if ur.role]
        if not any(role in user_roles for role in allowed_roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Quyền truy cập bị từ chối: Yêu cầu vai trò {', '.join(allowed_roles)}.",
            )
        return current_user

    return role_checker