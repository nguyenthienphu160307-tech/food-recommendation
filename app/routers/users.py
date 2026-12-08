from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.rbac import get_current_user, RoleName
from app.models.user import User, UserProfile
from app.schemas.user import UserProfileUpdateSchema, UserProfileResponseSchema
from app.schemas.search import PrivacySettingsResponse, PrivacySettingsUpdateRequest
from app.services.privacy_service import LocationPrivacyService

router = APIRouter(prefix="/api/users", tags=["Hồ sơ người dùng (UserProfiles)"])


def _resolve_authorized_user(
    db: Session,
    current_user: User,
    target_user_id: Optional[int] = None,
    target_email: Optional[str] = None,
) -> User:
    if not hasattr(current_user, "id"):
        if target_user_id is not None:
            user = db.query(User).filter(User.id == target_user_id).first()
        elif target_email:
            user = db.query(User).filter(User.email == target_email.strip().lower()).first()
        else:
            user = None
        if not user:
            raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản người dùng tương ứng.")
        return user

    roles = [ur.role.name for ur in current_user.user_roles if ur.role]
    is_admin = RoleName.ADMIN in roles

    if target_user_id is not None:
        if not is_admin and target_user_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bạn không có quyền truy cập hồ sơ của người dùng khác.",
            )
        user = db.query(User).filter(User.id == target_user_id).first()
    elif target_email:
        clean_email = target_email.strip().lower()
        if not is_admin and (current_user.email or "").lower() != clean_email:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bạn không có quyền truy cập hồ sơ của người dùng khác.",
            )
        user = db.query(User).filter(User.email == clean_email).first()
    else:
        user = current_user

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy tài khoản người dùng tương ứng.",
        )
    return user


@router.get("/profile", response_model=UserProfileResponseSchema, summary="Lấy thông tin hồ sơ cá nhân")
def get_user_profile(
    email: Optional[str] = None,
    user_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = _resolve_authorized_user(db, current_user, target_user_id=user_id, target_email=email)

    profile = user.profile
    if not profile:
        profile = UserProfile(
            user_id=user.id,
            full_name=user.email.split("@")[0] if user.email else "Người dùng",
        )
        db.add(profile)
        db.commit()
        db.refresh(profile)

    return UserProfileResponseSchema(
        profile_id=profile.id,
        user_id=user.id,
        email=user.email,
        phone=user.phone_number,
        status=user.status,
        full_name=profile.full_name,
        avatar_url=profile.avatar_url or "https://images.unsplash.com/photo-1534528741775-53994a69daeb?auto=format&fit=crop&w=200&q=80",
        default_address=profile.default_address or "11 Nguyễn Đình Chiểu, Phường Đa Kao, Quận 1, TP.HCM",
        default_lat=profile.default_lat if profile.default_lat is not None else 10.7860000,
        default_lng=profile.default_lng if profile.default_lng is not None else 106.7003000,
    )


@router.put("/profile", response_model=UserProfileResponseSchema, summary="Cập nhật thông tin hồ sơ & Tọa độ mặc định")
def update_user_profile(
    payload: UserProfileUpdateSchema,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = _resolve_authorized_user(db, current_user, target_user_id=payload.user_id, target_email=payload.email)

    profile = user.profile
    if not profile:
        profile = UserProfile(user_id=user.id, full_name=payload.full_name)
        db.add(profile)
        db.flush()

    profile.full_name = payload.full_name
    if payload.avatar_url:
        profile.avatar_url = payload.avatar_url
    if payload.default_address is not None:
        profile.default_address = payload.default_address
    if payload.default_lat is not None:
        profile.default_lat = payload.default_lat
    if payload.default_lng is not None:
        profile.default_lng = payload.default_lng

    db.commit()
    db.refresh(profile)

    return UserProfileResponseSchema(
        profile_id=profile.id,
        user_id=user.id,
        email=user.email,
        phone=user.phone_number,
        status=user.status,
        full_name=profile.full_name,
        avatar_url=profile.avatar_url,
        gender=getattr(payload, "gender", None) or "Nam",
        date_of_birth=getattr(payload, "date_of_birth", None),
        default_address=profile.default_address,
        default_lat=profile.default_lat,
        default_lng=profile.default_lng,
    )


@router.get("/privacy", response_model=PrivacySettingsResponse, summary="Lấy cài đặt quyền riêng tư vị trí GPS")
def get_privacy_settings(
    user_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = _resolve_authorized_user(db, current_user, target_user_id=user_id)
    settings = LocationPrivacyService.get_privacy_settings(user.id, db)
    return PrivacySettingsResponse(
        user_id=user.id,
        share_exact_location=settings["share_exact_location"],
        auto_purge_location=settings["auto_purge_location"],
        profile_exists=settings["profile_exists"],
    )


@router.put("/privacy", response_model=PrivacySettingsResponse, summary="Cập nhật cài đặt quyền riêng tư vị trí GPS")
def update_privacy_settings(
    payload: PrivacySettingsUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = _resolve_authorized_user(db, current_user, target_user_id=payload.user_id)
    try:
        profile = LocationPrivacyService.update_privacy_settings(
            user_id=user.id,
            share_exact_location=payload.share_exact_location,
            auto_purge_location=payload.auto_purge_location,
            db=db,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))

    return PrivacySettingsResponse(
        user_id=user.id,
        share_exact_location=profile.share_exact_location,
        auto_purge_location=profile.auto_purge_location,
        profile_exists=True,
    )