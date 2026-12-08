from datetime import datetime, timedelta
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.email import send_otp_email
from app.core.rbac import oauth2_scheme, revoke_token
from app.core.security import create_access_token, generate_otp, hash_password, verify_password
from app.models.user import OTPStorage, Role, User, UserProfile, UserRole
from app.schemas.auth import (
    LoginRequest,
    LoginResponse,
    RegisterRequest,
    RegisterResponse,
    SendOTPRequest,
    StandardResponse,
    TokensResponse,
    UserDataResponse,
)

router = APIRouter(prefix="/api/auth", tags=["Xác thực & Tài khoản (Auth)"])


@router.post(
    "/send-otp",
    response_model=StandardResponse,
    status_code=status.HTTP_200_OK,
    summary="Gửi mã OTP đăng ký tài khoản",
)
def send_otp(
    payload: SendOTPRequest,
    db: Session = Depends(get_db),
):
    """Kiểm tra trùng lặp tài khoản, sinh mã OTP 6 số có hiệu lực 5 phút và gửi qua Email."""
    if not payload.email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Hệ thống gửi mã OTP qua Email. Vui lòng cung cấp địa chỉ Email của bạn.",
        )

    filters = [User.email == payload.email]
    if payload.phone_number:
        filters.append(User.phone_number == payload.phone_number)

    if db.query(User).filter(or_(*filters)).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email hoặc số điện thoại này đã được đăng ký tài khoản.",
        )

    otp_code = generate_otp(6)
    expired_at = datetime.utcnow() + timedelta(minutes=5)

    send_otp_email(to_email=payload.email, otp_code=otp_code)

    new_otp = OTPStorage(
        contact=payload.email,
        otp_code=otp_code,
        expired_at=expired_at,
        is_used=False,
    )
    db.add(new_otp)
    db.commit()

    return StandardResponse(
        message=f"Mã OTP đã được gửi tới {payload.email}. Vui lòng nhập mã để hoàn tất đăng ký.",
        detail=f"Mã OTP có hiệu lực trong 5 phút đến {expired_at.strftime('%H:%M:%S')}.",
        otp_code=otp_code,
    )


@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Đăng ký tài khoản mới kèm xác thực OTP",
)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    """Xác thực mã OTP, băm mật khẩu Bcrypt và khởi tạo tài khoản, hồ sơ cùng vai trò mặc định."""
    contact = payload.email if payload.email else payload.phone_number

    otp_record = (
        db.query(OTPStorage)
        .filter(
            OTPStorage.contact == contact,
            OTPStorage.is_used.is_(False),
        )
        .order_by(OTPStorage.id.desc())
        .first()
    )

    if not otp_record or otp_record.otp_code != payload.otp_code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mã xác thực OTP không chính xác hoặc không tồn tại.",
        )

    if datetime.utcnow() > otp_record.expired_at:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mã OTP đã hết hạn hiệu lực. Vui lòng yêu cầu cấp mã mới.",
        )

    filters = []
    if payload.email:
        filters.append(User.email == payload.email)
    if payload.phone_number:
        filters.append(User.phone_number == payload.phone_number)

    if db.query(User).filter(or_(*filters)).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email hoặc số điện thoại này đã được đăng ký tài khoản.",
        )

    new_user = User(
        email=payload.email,
        phone_number=payload.phone_number,
        hashed_password=hash_password(payload.password),
        status="active",
    )
    db.add(new_user)
    db.flush()

    db.add(UserProfile(user_id=new_user.id, full_name=payload.full_name))

    default_role = db.query(Role).filter(Role.name == "user").first()
    if not default_role:
        default_role = Role(name="user", description="Người dùng hệ thống thông thường")
        db.add(default_role)
        db.flush()

    db.add(UserRole(user_id=new_user.id, role_id=default_role.id))
    otp_record.is_used = True

    db.commit()
    db.refresh(new_user)

    return RegisterResponse(
        message="Đăng ký tài khoản thành công!",
        data=UserDataResponse(
            id=new_user.id,
            email=new_user.email,
            phone_number=new_user.phone_number,
            full_name=payload.full_name,
            status=new_user.status,
            role=default_role.name,
            created_at=new_user.created_at,
        ),
    )


@router.post(
    "/login",
    response_model=LoginResponse,
    status_code=status.HTTP_200_OK,
    summary="Đăng nhập tài khoản",
)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    """Xác thực thông tin đăng nhập, kiểm tra trạng thái tài khoản và cấp phát JWT Access Token."""
    filters = []
    if payload.email:
        filters.append(User.email == payload.email)
    if payload.phone_number:
        filters.append(User.phone_number == payload.phone_number)

    user = db.query(User).filter(or_(*filters)).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tài khoản hoặc mật khẩu không chính xác.",
        )

    if user.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tài khoản của bạn đã bị khóa hoặc chưa kích hoạt. Vui lòng liên hệ quản trị viên.",
        )

    user.last_login = datetime.utcnow()
    db.commit()

    full_name = user.profile.full_name if user.profile else "Người dùng"
    role_name = user.user_roles[0].role.name if user.user_roles and user.user_roles[0].role else "user"

    access_token = create_access_token(user.id, claims={"email": user.email, "role": role_name})

    return LoginResponse(
        message="Đăng nhập thành công!",
        user=UserDataResponse(
            id=user.id,
            email=user.email,
            phone_number=user.phone_number,
            full_name=full_name,
            status=user.status,
            role=role_name,
            created_at=user.created_at,
        ),
        token=access_token,
        tokens=TokensResponse(access_token=access_token),
    )


@router.post(
    "/logout",
    status_code=status.HTTP_200_OK,
    summary="Đăng xuất & thu hồi JWT Token",
)
def logout(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
):
    """Đưa Access Token hiện tại vào danh sách thu hồi."""
    if credentials and credentials.credentials:
        revoke_token(db, credentials.credentials)
    return {"message": "Đăng xuất thành công!"}