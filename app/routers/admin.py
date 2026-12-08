from datetime import datetime, timedelta
import math
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.rbac import get_current_admin
from app.models.restaurant import Restaurant, RestaurantAmenity, RestaurantImage
from app.models.search import SearchSession
from app.models.user import RevokedToken, Role, User, UserProfile, UserRole

admin_router = APIRouter(
    prefix="/api/admin",
    tags=["Quản trị hệ thống (Admin Portal)"],
    dependencies=[Depends(get_current_admin)],
)


class UpdateUserStatusRequest(BaseModel):
    status: str = Field(..., description="Trạng thái tài khoản: 'active' hoặc 'locked'")
    reason: Optional[str] = Field(None, description="Lý do khóa hoặc mở khóa tài khoản")


class UpdateUserRequest(BaseModel):
    full_name: Optional[str] = Field(None, min_length=2, max_length=100)
    email: Optional[str] = Field(None, max_length=255)
    phone_number: Optional[str] = Field(None, max_length=20)
    role: Optional[str] = Field(None, description="Vai trò hệ thống: 'user' hoặc 'admin'")
    status: Optional[str] = Field(None, description="Trạng thái tài khoản: 'active' hoặc 'locked'")
    default_address: Optional[str] = Field(None, max_length=255)
    default_lat: Optional[float] = Field(None, ge=-90.0, le=90.0)
    default_lng: Optional[float] = Field(None, ge=-180.0, le=180.0)


class UpdateRestaurantStatusRequest(BaseModel):
    status: str = Field(..., description="Trạng thái nhà hàng: 'active', 'inactive', 'hidden', 'closed'")


class UpdateReportStatusRequest(BaseModel):
    status: str = Field(..., description="Trạng thái báo cáo: 'resolved', 'dismissed', 'pending'")
    admin_note: Optional[str] = Field(None, description="Ghi chú xử lý của Quản trị viên")


class AmenityPayload(BaseModel):
    has_parking: bool = Field(False, description="Có chỗ đỗ xe ô tô/xe máy")
    has_private_room: bool = Field(False, description="Có phòng VIP riêng")
    has_outdoor: bool = Field(False, description="Có không gian ngoài trời")
    pet_friendly: bool = Field(False, description="Cho phép thú cưng")
    vegetarian_support: bool = Field(False, description="Có phục vụ món chay")


class CreateRestaurantRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=255, description="Tên nhà hàng")
    description: Optional[str] = Field(None, description="Mô tả giới thiệu quán")
    address: str = Field(..., min_length=5, max_length=255, description="Địa chỉ chi tiết")
    phone_number: Optional[str] = Field(None, max_length=20, description="Số điện thoại liên hệ")
    cuisine_type: Optional[str] = Field("Món Việt", max_length=100, description="Thể loại ẩm thực")
    latitude: float = Field(..., ge=-90.0, le=90.0, description="Tọa độ GPS vĩ độ (Latitude)")
    longitude: float = Field(..., ge=-180.0, le=180.0, description="Tọa độ GPS kinh độ (Longitude)")
    min_price: float = Field(default=0.0, ge=0.0, description="Giá thấp nhất (VNĐ)")
    max_price: float = Field(default=0.0, ge=0.0, description="Giá cao nhất (VNĐ)")
    open_hours: Optional[str] = Field("08:00 - 22:00", description="Giờ mở cửa (VD: '08:00 - 22:00')")
    status: Optional[str] = Field("active", description="Trạng thái: 'active', 'inactive', 'hidden', 'closed'")
    image_url: Optional[str] = Field(None, description="URL ảnh bìa đại diện của nhà hàng")
    amenities: Optional[AmenityPayload] = Field(default_factory=AmenityPayload, description="Tiện ích của quán")


class UpdateRestaurantRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=255, description="Tên nhà hàng")
    description: Optional[str] = None
    address: Optional[str] = Field(None, min_length=5, max_length=255, description="Địa chỉ chi tiết")
    phone_number: Optional[str] = None
    cuisine_type: Optional[str] = None
    latitude: Optional[float] = Field(None, ge=-90.0, le=90.0, description="Tọa độ GPS vĩ độ")
    longitude: Optional[float] = Field(None, ge=-180.0, le=180.0, description="Tọa độ GPS kinh độ")
    min_price: Optional[float] = Field(None, ge=0.0, description="Giá thấp nhất (VNĐ)")
    max_price: Optional[float] = Field(None, ge=0.0, description="Giá cao nhất (VNĐ)")
    open_hours: Optional[str] = None
    status: Optional[str] = Field(None, description="Trạng thái: 'active', 'inactive', 'hidden', 'closed'")
    image_url: Optional[str] = None
    amenities: Optional[AmenityPayload] = None


def _format_restaurant_detail(r: Restaurant) -> Dict[str, Any]:
    """Chuẩn hóa định dạng dữ liệu chi tiết một nhà hàng."""
    cover_image = next((img.image_url for img in r.images if img.is_cover), None)
    if not cover_image and r.images:
        cover_image = r.images[0].image_url

    return {
        "id": r.id,
        "name": r.name,
        "description": r.description,
        "address": r.address,
        "phone_number": r.phone_number,
        "cuisine_type": r.cuisine_type,
        "latitude": r.latitude,
        "longitude": r.longitude,
        "min_price": r.min_price,
        "max_price": r.max_price,
        "avg_rating": r.avg_rating,
        "total_reviews": r.total_reviews,
        "status": r.status,
        "open_hours": r.open_hours,
        "image": cover_image,
        "created_at": r.created_at.strftime("%d/%m/%Y %H:%M") if r.created_at else None,
        "updated_at": r.updated_at.strftime("%d/%m/%Y %H:%M") if r.updated_at else None,
        "amenities": {
            "has_parking": r.amenities.has_parking if r.amenities else False,
            "has_private_room": r.amenities.has_private_room if r.amenities else False,
            "has_outdoor": r.amenities.has_outdoor if r.amenities else False,
            "pet_friendly": r.amenities.pet_friendly if r.amenities else False,
            "vegetarian_support": r.amenities.vegetarian_support if r.amenities else False,
        },
    }


@admin_router.get(
    "/stats",
    summary="Lấy số liệu KPI thống kê tổng quan hệ thống cho Admin Dashboard",
)
def get_dashboard_stats(
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> Dict[str, Any]:
    total_users = db.query(func.count(User.id)).scalar() or 0
    active_users = db.query(func.count(User.id)).filter(User.status == "active").scalar() or 0
    locked_users = db.query(func.count(User.id)).filter(User.status == "locked").scalar() or 0
    week_ago = datetime.utcnow() - timedelta(days=7)
    new_users_this_week = db.query(func.count(User.id)).filter(User.created_at >= week_ago).scalar() or 0

    total_restaurants = db.query(func.count(Restaurant.id)).scalar() or 0
    active_restaurants = db.query(func.count(Restaurant.id)).filter(Restaurant.status == "active").scalar() or 0
    hidden_restaurants = db.query(func.count(Restaurant.id)).filter(Restaurant.status != "active").scalar() or 0

    cuisine_counts = (
        db.query(Restaurant.cuisine_type, func.count(Restaurant.id))
        .group_by(Restaurant.cuisine_type)
        .all()
    )
    cuisines_distribution = [
        {"cuisine": row[0] or "Khác", "count": row[1]}
        for row in cuisine_counts
    ]

    restaurants = db.query(Restaurant.address).all()
    district_map: Dict[str, int] = {}
    for r in restaurants:
        parts = [p.strip() for p in r.address.split(",")]
        district = parts[-2] if len(parts) >= 2 else "Khác"
        district_map[district] = district_map.get(district, 0) + 1

    districts_distribution = [
        {"district": k, "count": v}
        for k, v in district_map.items()
    ]

    return {
        "status": "success",
        "data": {
            "users": {
                "total": total_users,
                "active": active_users,
                "locked": locked_users,
                "new_this_week": new_users_this_week,
            },
            "restaurants": {
                "total": total_restaurants,
                "active": active_restaurants,
                "hidden": hidden_restaurants,
                "avg_rating": round(float(db.query(func.avg(Restaurant.avg_rating)).scalar() or 4.5), 1),
            },
            "reports": {
                "pending": sum(1 for r in MOCK_REPORTS if r["status"] == "pending"),
                "resolved": sum(1 for r in MOCK_REPORTS if r["status"] == "resolved"),
                "total": len(MOCK_REPORTS),
            },
            "distributions": {
                "cuisines": cuisines_distribution,
                "districts": districts_distribution,
            },
            "admin_info": {
                "id": admin.id,
                "email": admin.email,
                "full_name": admin.profile.full_name if admin.profile else "Quản trị viên",
                "role": "admin",
            },
        },
    }


@admin_router.get(
    "/users",
    summary="Lấy danh sách người dùng kèm bộ lọc, tìm kiếm và phân trang",
)
def get_users_list(
    keyword: Optional[str] = Query(None, description="Tìm theo tên, email hoặc SĐT"),
    search: Optional[str] = Query(None, description="Từ khóa tìm kiếm"),
    status_filter: Optional[str] = Query(None, description="Lọc theo trạng thái: 'active', 'locked'"),
    status: Optional[str] = Query(None, description="Trạng thái lọc"),
    role_filter: Optional[str] = Query(None, description="Lọc theo vai trò: 'user', 'admin'"),
    role: Optional[str] = Query(None, description="Vai trò lọc"),
    page: int = Query(1, ge=1, description="Số trang hiện tại"),
    limit: int = Query(50, ge=1, le=100, description="Số lượng bản ghi mỗi trang"),
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> Dict[str, Any]:
    effective_kw = keyword or search
    effective_status = status_filter or status
    effective_role = role_filter or role

    query = db.query(User)

    if effective_status:
        query = query.filter(User.status == effective_status)

    if effective_kw:
        kw = f"%{effective_kw.strip()}%"
        query = query.outerjoin(UserProfile).filter(
            (User.email.ilike(kw))
            | (User.phone_number.ilike(kw))
            | (UserProfile.full_name.ilike(kw))
        )

    users = query.order_by(User.id.desc()).all()

    session_counts = (
        db.query(SearchSession.user_id, func.count(SearchSession.session_id))
        .filter(SearchSession.status == "active", SearchSession.user_id.isnot(None))
        .group_by(SearchSession.user_id)
        .all()
    )
    active_sessions_map = {uid: count for uid, count in session_counts}

    result = []
    for u in users:
        user_roles = [ur.role.name for ur in u.user_roles if ur.role]
        if effective_role and effective_role not in user_roles:
            continue

        result.append({
            "id": u.id,
            "email": u.email,
            "phone_number": u.phone_number,
            "status": u.status,
            "role": user_roles[0] if user_roles else "user",
            "roles": user_roles,
            "full_name": u.profile.full_name if u.profile else "Chưa cập nhật",
            "avatar_url": u.profile.avatar_url if u.profile else None,
            "default_address": u.profile.default_address if u.profile else None,
            "default_lat": u.profile.default_lat if u.profile else None,
            "default_lng": u.profile.default_lng if u.profile else None,
            "last_login": u.last_login.strftime("%d/%m/%Y %H:%M") if getattr(u, "last_login", None) else None,
            "created_at": u.created_at.strftime("%d/%m/%Y %H:%M") if u.created_at else None,
            "updated_at": u.updated_at.strftime("%d/%m/%Y %H:%M") if u.updated_at else None,
            "active_sessions_count": active_sessions_map.get(u.id, 0),
        })

    total_items = len(result)
    start_idx = (page - 1) * limit
    paginated_data = result[start_idx : start_idx + limit]
    total_pages = math.ceil(total_items / limit) if total_items > 0 else 1

    return {
        "status": "success",
        "total": total_items,
        "data": paginated_data,
        "pagination": {
            "page": page,
            "limit": limit,
            "total_pages": total_pages,
            "total_items": total_items,
        },
    }


@admin_router.get(
    "/users/{user_id}",
    summary="Xem chi tiết người dùng để quản trị",
)
def get_user_detail(
    user_id: int,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="Không tìm thấy người dùng.")

    roles = [ur.role.name for ur in target.user_roles if ur.role]
    profile = target.profile
    return {
        "status": "success",
        "data": {
            "id": target.id,
            "email": target.email,
            "phone_number": target.phone_number,
            "status": target.status,
            "role": roles[0] if roles else "user",
            "roles": roles,
            "full_name": profile.full_name if profile else "Chưa cập nhật",
            "avatar_url": profile.avatar_url if profile else None,
            "default_address": profile.default_address if profile else None,
            "default_lat": profile.default_lat if profile else None,
            "default_lng": profile.default_lng if profile else None,
        },
    }


@admin_router.patch("/users/{user_id}", summary="Cập nhật thông tin và phân quyền người dùng")
@admin_router.put("/users/{user_id}", summary="Cập nhật thông tin và phân quyền người dùng")
def update_user(
    user_id: int,
    req: UpdateUserRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="Không tìm thấy người dùng.")

    if req.email is not None:
        email = req.email.strip().lower()
        if email:
            duplicate = db.query(User).filter(User.email == email, User.id != user_id).first()
            if duplicate:
                raise HTTPException(status_code=400, detail="Email này đã được sử dụng.")
            target.email = email

    if req.phone_number is not None:
        phone = req.phone_number.strip() or None
        if phone:
            duplicate = db.query(User).filter(User.phone_number == phone, User.id != user_id).first()
            if duplicate:
                raise HTTPException(status_code=400, detail="Số điện thoại này đã được sử dụng.")
        target.phone_number = phone

    if req.status is not None:
        status_value = req.status.strip().lower()
        if status_value not in ("active", "locked"):
            raise HTTPException(status_code=400, detail="Trạng thái phải là 'active' hoặc 'locked'.")
        target.status = status_value
        if status_value == "locked":
            now = datetime.utcnow()
            active_sessions = db.query(SearchSession).filter(
                SearchSession.user_id == target.id,
                SearchSession.status == "active",
            ).all()
            for search_session in active_sessions:
                search_session.status = "closed"
                search_session.ended_at = now
                search_session.closed_reason = "account_locked"
            db.add(RevokedToken(
                token=f"revoked_user_all_tokens_{target.id}_{now.strftime('%Y%m%d%H%M%S%f')}",
                token_type="access",
                user_id=target.id,
                revoked_at=now,
            ))

    profile = target.profile
    if not profile:
        profile = UserProfile(user_id=target.id, full_name=req.full_name or target.email.split("@")[0])
        db.add(profile)
        db.flush()

    if req.full_name is not None:
        profile.full_name = req.full_name.strip()
    if req.default_address is not None:
        profile.default_address = req.default_address.strip() or None
    if req.default_lat is not None:
        profile.default_lat = req.default_lat
    if req.default_lng is not None:
        profile.default_lng = req.default_lng

    if req.role is not None:
        role_name = req.role.strip().lower()
        if role_name not in ("user", "admin"):
            raise HTTPException(status_code=400, detail="Vai trò phải là 'user' hoặc 'admin'.")

        role = db.query(Role).filter(Role.name == role_name).first()
        if not role:
            role = Role(name=role_name, description="Vai trò quản trị" if role_name == "admin" else "Người dùng thông thường")
            db.add(role)
            db.flush()

        target.user_roles = [UserRole(user_id=target.id, role_id=role.id)]

    target.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(target)

    roles = [ur.role.name for ur in target.user_roles if ur.role]
    return {
        "status": "success",
        "message": "Cập nhật thông tin người dùng thành công.",
        "data": {
            "id": target.id,
            "email": target.email,
            "phone_number": target.phone_number,
            "status": target.status,
            "role": roles[0] if roles else "user",
            "roles": roles,
            "full_name": profile.full_name,
            "avatar_url": profile.avatar_url,
            "default_address": profile.default_address,
            "default_lat": profile.default_lat,
            "default_lng": profile.default_lng,
        },
    }


@admin_router.patch(
    "/users/{user_id}/status",
    summary="Khóa hoặc mở khóa tài khoản người dùng",
)
@admin_router.put(
    "/users/{user_id}/status",
    summary="Khóa hoặc mở khóa tài khoản người dùng",
)
def update_user_status(
    user_id: int,
    req: UpdateUserStatusRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> Dict[str, Any]:
    new_status = req.status.strip().lower()
    if new_status not in ["active", "locked"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Trạng thái không hợp lệ. Chỉ chấp nhận 'active' hoặc 'locked'.",
        )

    target_user = db.query(User).filter(User.id == user_id).first()
    if not target_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy người dùng với ID={user_id}.",
        )

    if target_user.id == admin.id and new_status == "locked":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Không thể tự khóa tài khoản Quản trị viên đang đăng nhập.",
        )

    old_status = target_user.status
    target_user.status = new_status
    now_utc = datetime.utcnow()
    target_user.updated_at = now_utc

    revoked_sessions_count = 0
    if new_status == "locked":
        active_sessions = (
            db.query(SearchSession)
            .filter(SearchSession.user_id == target_user.id, SearchSession.status == "active")
            .all()
        )
        revoked_sessions_count = len(active_sessions)
        for s in active_sessions:
            s.status = "closed"
            s.ended_at = now_utc
            s.closed_reason = "account_locked"

        db.add(
            RevokedToken(
                token=f"revoked_user_all_tokens_{target_user.id}_{now_utc.strftime('%Y%m%d%H%M%S%f')}",
                token_type="access",
                user_id=target_user.id,
                revoked_at=now_utc,
            )
        )

    db.commit()
    db.refresh(target_user)

    message = (
        f"Đã khóa tài khoản #{user_id} ({target_user.email}) thành công."
        if new_status == "locked"
        else f"Đã mở khóa tài khoản #{user_id} ({target_user.email}) thành công."
    )

    return {
        "status": "success",
        "message": message,
        "user_id": target_user.id,
        "old_status": old_status,
        "new_status": target_user.status,
        "revoked_sessions_count": revoked_sessions_count,
        "reason": req.reason,
        "updated_at": target_user.updated_at.strftime("%d/%m/%Y %H:%M") if target_user.updated_at else None,
    }


@admin_router.get(
    "/restaurants",
    summary="Lấy danh sách nhà hàng phục vụ Quản trị viên",
)
def get_restaurants_list(
    keyword: Optional[str] = Query(None, description="Tìm theo tên nhà hàng hoặc địa chỉ"),
    status_filter: Optional[str] = Query(None, description="Lọc theo trạng thái: 'active', 'inactive', 'hidden', 'closed'"),
    cuisine_filter: Optional[str] = Query(None, description="Lọc theo loại ẩm thực"),
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> Dict[str, Any]:
    query = db.query(Restaurant)

    if status_filter:
        query = query.filter(Restaurant.status == status_filter.lower())

    if cuisine_filter:
        query = query.filter(Restaurant.cuisine_type == cuisine_filter)

    if keyword:
        kw = f"%{keyword.strip()}%"
        query = query.filter((Restaurant.name.ilike(kw)) | (Restaurant.address.ilike(kw)))

    restaurants = query.order_by(Restaurant.id.desc()).all()
    result = [_format_restaurant_detail(r) for r in restaurants]

    return {
        "status": "success",
        "total": len(result),
        "data": result,
    }


@admin_router.post(
    "/restaurants",
    status_code=status.HTTP_201_CREATED,
    summary="Thêm mới nhà hàng vào hệ thống",
)
def create_restaurant(
    req: CreateRestaurantRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> Dict[str, Any]:
    if req.max_price < req.min_price:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Khoảng giá không hợp lệ: Giá tối đa (max_price) phải lớn hơn hoặc bằng giá tối thiểu (min_price).",
        )

    norm_status = req.status.lower() if req.status else "active"
    if norm_status not in ["active", "inactive", "hidden", "closed"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Trạng thái không hợp lệ. Chỉ chấp nhận: 'active', 'inactive', 'hidden', 'closed'.",
        )

    new_restaurant = Restaurant(
        name=req.name.strip(),
        description=req.description,
        address=req.address.strip(),
        phone_number=req.phone_number,
        cuisine_type=req.cuisine_type or "Món Việt",
        latitude=req.latitude,
        longitude=req.longitude,
        min_price=req.min_price,
        max_price=req.max_price,
        open_hours=req.open_hours or "08:00 - 22:00",
        status=norm_status,
        avg_rating=0.0,
        total_reviews=0,
    )
    db.add(new_restaurant)
    db.commit()
    db.refresh(new_restaurant)

    amenities_data = req.amenities or AmenityPayload()
    db.add(
        RestaurantAmenity(
            restaurant_id=new_restaurant.id,
            has_parking=amenities_data.has_parking,
            has_private_room=amenities_data.has_private_room,
            has_outdoor=amenities_data.has_outdoor,
            pet_friendly=amenities_data.pet_friendly,
            vegetarian_support=amenities_data.vegetarian_support,
        )
    )

    if req.image_url:
        db.add(
            RestaurantImage(
                restaurant_id=new_restaurant.id,
                image_url=req.image_url,
                caption="Ảnh đại diện quán",
                is_cover=True,
                display_order=0,
            )
        )

    db.commit()
    db.refresh(new_restaurant)

    return {
        "status": "success",
        "message": f"Thêm mới nhà hàng '{new_restaurant.name}' thành công!",
        "data": _format_restaurant_detail(new_restaurant),
    }


@admin_router.get(
    "/restaurants/{restaurant_id}",
    summary="Xem chi tiết thông tin nhà hàng",
)
def get_restaurant_detail(
    restaurant_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> Dict[str, Any]:
    r = db.query(Restaurant).filter(Restaurant.id == restaurant_id).first()
    if not r:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy nhà hàng với ID={restaurant_id}.",
        )

    return {
        "status": "success",
        "data": _format_restaurant_detail(r),
    }


@admin_router.put(
    "/restaurants/{restaurant_id}",
    summary="Cập nhật toàn diện thông tin nhà hàng",
)
def update_restaurant(
    restaurant_id: int,
    req: UpdateRestaurantRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> Dict[str, Any]:
    r = db.query(Restaurant).filter(Restaurant.id == restaurant_id).first()
    if not r:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy nhà hàng với ID={restaurant_id}.",
        )

    new_min = req.min_price if req.min_price is not None else r.min_price
    new_max = req.max_price if req.max_price is not None else r.max_price
    if new_max < new_min:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Khoảng giá không hợp lệ: Giá tối đa (max_price) phải lớn hơn hoặc bằng giá tối thiểu (min_price).",
        )

    if req.name is not None:
        r.name = req.name.strip()
    if req.description is not None:
        r.description = req.description
    if req.address is not None:
        r.address = req.address.strip()
    if req.phone_number is not None:
        r.phone_number = req.phone_number
    if req.cuisine_type is not None:
        r.cuisine_type = req.cuisine_type
    if req.latitude is not None:
        r.latitude = req.latitude
    if req.longitude is not None:
        r.longitude = req.longitude
    if req.min_price is not None:
        r.min_price = req.min_price
    if req.max_price is not None:
        r.max_price = req.max_price
    if req.open_hours is not None:
        r.open_hours = req.open_hours
    if req.status is not None:
        norm_status = req.status.lower()
        if norm_status not in ["active", "inactive", "hidden", "closed"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Trạng thái không hợp lệ. Chỉ chấp nhận: 'active', 'inactive', 'hidden', 'closed'.",
            )
        r.status = norm_status

    if req.amenities is not None:
        if not r.amenities:
            r.amenities = RestaurantAmenity(restaurant_id=r.id)
            db.add(r.amenities)
        r.amenities.has_parking = req.amenities.has_parking
        r.amenities.has_private_room = req.amenities.has_private_room
        r.amenities.has_outdoor = req.amenities.has_outdoor
        r.amenities.pet_friendly = req.amenities.pet_friendly
        r.amenities.vegetarian_support = req.amenities.vegetarian_support
        r.amenities.updated_at = datetime.utcnow()

    if req.image_url is not None:
        cover_img = next((img for img in r.images if img.is_cover), None)
        if cover_img:
            cover_img.image_url = req.image_url
        else:
            db.add(
                RestaurantImage(
                    restaurant_id=r.id,
                    image_url=req.image_url,
                    caption="Ảnh đại diện quán",
                    is_cover=True,
                    display_order=0,
                )
            )

    r.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(r)

    return {
        "status": "success",
        "message": f"Cập nhật thông tin nhà hàng '{r.name}' thành công!",
        "data": _format_restaurant_detail(r),
    }


@admin_router.put(
    "/restaurants/{restaurant_id}/amenities",
    summary="Cập nhật tiện ích của nhà hàng",
)
def update_restaurant_amenities(
    restaurant_id: int,
    req: AmenityPayload,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> Dict[str, Any]:
    r = db.query(Restaurant).filter(Restaurant.id == restaurant_id).first()
    if not r:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy nhà hàng với ID={restaurant_id}.",
        )

    if not r.amenities:
        r.amenities = RestaurantAmenity(restaurant_id=r.id)
        db.add(r.amenities)

    r.amenities.has_parking = req.has_parking
    r.amenities.has_private_room = req.has_private_room
    r.amenities.has_outdoor = req.has_outdoor
    r.amenities.pet_friendly = req.pet_friendly
    r.amenities.vegetarian_support = req.vegetarian_support
    r.amenities.updated_at = datetime.utcnow()

    db.commit()
    db.refresh(r)

    return {
        "status": "success",
        "message": f"Cập nhật tiện ích cho nhà hàng '{r.name}' thành công!",
        "data": _format_restaurant_detail(r)["amenities"],
    }


@admin_router.delete(
    "/restaurants/{restaurant_id}",
    summary="Xóa vĩnh viễn nhà hàng khỏi hệ thống",
)
def delete_restaurant(
    restaurant_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> Dict[str, Any]:
    r = db.query(Restaurant).filter(Restaurant.id == restaurant_id).first()
    if not r:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy nhà hàng với ID={restaurant_id}.",
        )

    deleted_name = r.name
    db.delete(r)
    db.commit()

    return {
        "status": "success",
        "message": f"Đã xóa vĩnh viễn nhà hàng '{deleted_name}' (ID={restaurant_id}) thành công khỏi hệ thống.",
        "deleted_id": restaurant_id,
    }


@admin_router.put(
    "/restaurants/{restaurant_id}/status",
    summary="Cập nhật trạng thái hiển thị của nhà hàng",
)
def update_restaurant_status(
    restaurant_id: int,
    req: UpdateRestaurantStatusRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> Dict[str, Any]:
    norm_status = req.status.lower()
    if norm_status not in ["active", "inactive", "hidden", "closed"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Trạng thái không hợp lệ. Chỉ chấp nhận: 'active', 'inactive', 'hidden', 'closed'.",
        )

    r = db.query(Restaurant).filter(Restaurant.id == restaurant_id).first()
    if not r:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy nhà hàng với ID={restaurant_id}.",
        )

    old_status = r.status
    r.status = norm_status
    r.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(r)

    return {
        "status": "success",
        "message": f"Đã cập nhật trạng thái nhà hàng '{r.name}' thành '{r.status}'.",
        "restaurant_id": r.id,
        "old_status": old_status,
        "new_status": r.status,
    }


MOCK_REPORTS: List[Dict[str, Any]] = [
    {
        "id": 1,
        "type": "Sai thông tin giá",
        "target_type": "restaurant",
        "target_id": 3,
        "target_name": "Quán Nướng Khói Sài Gòn",
        "reporter_name": "Nguyễn Minh Tuấn",
        "reporter_email": "tuan.nguyen@gmail.com",
        "content": "Giá thực tế tại quán cao hơn so với thông tin hiển thị trên app khoảng 30.000đ/món.",
        "created_at": "09/11/2026 14:20",
        "status": "pending",
        "admin_note": None,
    },
    {
        "id": 2,
        "type": "Tài khoản spam đánh giá",
        "target_type": "user",
        "target_id": 4,
        "target_name": "Tài khoản user.spam99@foodai.vn",
        "reporter_name": "Trần Thị Mai",
        "reporter_email": "mai.tran@gmail.com",
        "content": "Người dùng này liên tục copy 1 nội dung bình luận rác và rate 1 sao vô cớ cho các quán chay.",
        "created_at": "09/11/2026 18:05",
        "status": "pending",
        "admin_note": None,
    },
    {
        "id": 3,
        "type": "Quán đã đóng cửa",
        "target_type": "restaurant",
        "target_id": 12,
        "target_name": "Lẩu Nướng Gió Biển",
        "reporter_name": "Lê Văn Hùng",
        "reporter_email": "hung.le@gmail.com",
        "content": "Địa điểm này đã trả mặt bằng và dừng hoạt động từ tuần trước.",
        "created_at": "08/11/2026 10:15",
        "status": "pending",
        "admin_note": None,
    },
    {
        "id": 4,
        "type": "Bình luận xúc phạm",
        "target_type": "review",
        "target_id": 8,
        "target_name": "Đánh giá tại Sushi Hokkaido Sachi",
        "reporter_name": "Chủ nhà hàng",
        "reporter_email": "owner.hokkaido@sachi.vn",
        "content": "Bình luận chứa từ ngữ khiếm nhã, thóa mạ nhân viên phục vụ.",
        "created_at": "07/11/2026 09:30",
        "status": "resolved",
        "admin_note": "Đã ẩn bình luận và gửi cảnh cáo tới người dùng.",
    },
]


@admin_router.get(
    "/reports",
    summary="Lấy danh sách phản ánh và báo cáo vi phạm",
)
def get_reports_list(
    status_filter: Optional[str] = Query(None, description="Lọc: 'pending', 'resolved', 'dismissed'"),
    admin: User = Depends(get_current_admin),
) -> Dict[str, Any]:
    reports = [r for r in MOCK_REPORTS if r["status"] == status_filter] if status_filter else MOCK_REPORTS

    return {
        "status": "success",
        "total": len(reports),
        "data": reports,
    }


@admin_router.put(
    "/reports/{report_id}/status",
    summary="Cập nhật trạng thái xử lý báo cáo vi phạm",
)
def update_report_status(
    report_id: int,
    req: UpdateReportStatusRequest,
    admin: User = Depends(get_current_admin),
) -> Dict[str, Any]:
    target = next((r for r in MOCK_REPORTS if r["id"] == report_id), None)

    if not target:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy báo cáo với ID={report_id}.",
        )

    target["status"] = req.status
    if req.admin_note:
        target["admin_note"] = req.admin_note

    return {
        "status": "success",
        "message": f"Đã cập nhật trạng thái báo cáo #{report_id} thành '{req.status}'.",
        "data": target,
    }