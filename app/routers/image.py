from typing import List
from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.image import (
    RestaurantImageBatchCreate,
    RestaurantImageCreate,
    RestaurantImageResponse,
    RestaurantImageUpdate,
    SetCoverResponse,
)
from app.services.image_service import ImageService

router = APIRouter(tags=["Quản lý Hình ảnh Nhà hàng (RestaurantImages)"])


@router.get(
    "/api/restaurants/{restaurant_id}/images",
    response_model=List[RestaurantImageResponse],
    status_code=status.HTTP_200_OK,
    summary="Lấy toàn bộ thư viện hình ảnh của nhà hàng",
)
def get_restaurant_images(
    restaurant_id: int,
    db: Session = Depends(get_db),
):
    """Truy vấn thư viện ảnh của nhà hàng, ưu tiên ảnh bìa chính và thứ tự hiển thị."""
    return ImageService.get_images_by_restaurant(db, restaurant_id)


@router.post(
    "/api/restaurants/{restaurant_id}/images",
    response_model=RestaurantImageResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Thêm ảnh mới bằng đường dẫn URL",
)
def add_restaurant_image(
    restaurant_id: int,
    payload: RestaurantImageCreate,
    db: Session = Depends(get_db),
):
    """Thêm một ảnh mới bằng URL và tự động cập nhật trạng thái ảnh bìa nếu cần."""
    return ImageService.add_image_url(db, restaurant_id, payload)


@router.post(
    "/api/restaurants/{restaurant_id}/images/batch",
    response_model=List[RestaurantImageResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Thêm nhiều ảnh cùng lúc bằng danh sách URL",
)
def add_restaurant_images_batch(
    restaurant_id: int,
    payload: RestaurantImageBatchCreate,
    db: Session = Depends(get_db),
):
    """Thêm hàng loạt ảnh bằng danh sách đường dẫn URL."""
    return ImageService.add_batch_images(db, restaurant_id, payload.images)


@router.post(
    "/api/restaurants/{restaurant_id}/images/upload",
    response_model=List[RestaurantImageResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Tải lên một hoặc nhiều tệp ảnh",
)
async def upload_restaurant_images(
    restaurant_id: int,
    files: List[UploadFile] = File(..., description="Danh sách các file ảnh (.jpg, .jpeg, .png, .webp)"),
    set_first_as_cover: bool = Form(False, description="Đặt ảnh đầu tiên trong đợt tải lên làm ảnh bìa"),
    db: Session = Depends(get_db),
):
    """Tải lên nhiều tệp ảnh, lưu vào thư mục tĩnh và ghi nhận vào cơ sở dữ liệu."""
    return await ImageService.upload_multiple_files(
        db=db,
        restaurant_id=restaurant_id,
        files=files,
        set_first_as_cover=set_first_as_cover,
    )


@router.get(
    "/api/restaurant-images/{image_id}",
    response_model=RestaurantImageResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy thông tin chi tiết một bức ảnh",
)
def get_image_detail(
    image_id: int,
    db: Session = Depends(get_db),
):
    """Truy vấn thông tin chi tiết một bức ảnh cụ thể."""
    return ImageService.get_image_by_id(db, image_id)


@router.put(
    "/api/restaurant-images/{image_id}",
    response_model=RestaurantImageResponse,
    status_code=status.HTTP_200_OK,
    summary="Cập nhật chú thích và thứ tự hiển thị của ảnh",
)
def update_image_info(
    image_id: int,
    payload: RestaurantImageUpdate,
    db: Session = Depends(get_db),
):
    """Chỉnh sửa chú thích và thứ tự hiển thị của ảnh."""
    return ImageService.update_image(db, image_id, payload)


@router.patch(
    "/api/restaurant-images/{image_id}/set-cover",
    response_model=SetCoverResponse,
    status_code=status.HTTP_200_OK,
    summary="Đặt một ảnh làm ảnh bìa chính của nhà hàng",
)
def set_cover_image(
    image_id: int,
    db: Session = Depends(get_db),
):
    """Chỉ định ảnh đại diện chính cho nhà hàng."""
    updated_img = ImageService.set_cover_image(db, image_id)
    return SetCoverResponse(
        image_id=updated_img.id,
        restaurant_id=updated_img.restaurant_id,
        is_cover=True,
        message=f"Đã đặt hình ảnh #{image_id} làm ảnh bìa chính của nhà hàng thành công!",
    )


@router.delete(
    "/api/restaurant-images/{image_id}",
    status_code=status.HTTP_200_OK,
    summary="Xóa một bức ảnh khỏi thư viện",
)
def delete_restaurant_image(
    image_id: int,
    db: Session = Depends(get_db),
):
    """Xóa bản ghi ảnh trong cơ sở dữ liệu và tệp vật lý trên máy chủ."""
    ImageService.delete_image(db, image_id)
    return {
        "status": "success",
        "message": f"Đã xóa hình ảnh #{image_id} khỏi thư viện thành công.",
    }