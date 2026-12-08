import os
import pytest
from fastapi.testclient import TestClient

os.environ["TESTING"] = "true"

from app.main import app
from app.core.database import Base, engine, SessionLocal
from app.core.security import hash_password, create_access_token
from app.core.guest_guard import reset_guest_chat_usage
from app.models.user import User, UserProfile, Role, UserRole
from app.models.restaurant import Restaurant, RestaurantAmenity


@pytest.fixture(scope="function")
def db_session():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        role_admin = Role(name="admin", description="Quản trị viên")
        role_user = Role(name="user", description="Người dùng")
        db.add_all([role_admin, role_user])
        db.flush()

        admin_user = User(
            email="qa_admin@foodai.vn",
            phone_number="0900000001",
            password_hash=hash_password("Admin@12345"),
            status="active",
        )
        normal_user = User(
            email="qa_user@foodai.vn",
            phone_number="0900000002",
            password_hash=hash_password("User@12345"),
            status="active",
        )
        other_user = User(
            email="qa_victim@foodai.vn",
            phone_number="0900000003",
            password_hash=hash_password("Victim@12345"),
            status="active",
        )
        db.add_all([admin_user, normal_user, other_user])
        db.flush()

        db.add_all([
            UserRole(user_id=admin_user.id, role_id=role_user.id),
            UserRole(user_id=admin_user.id, role_id=role_admin.id),
            UserRole(user_id=normal_user.id, role_id=role_user.id),
            UserRole(user_id=other_user.id, role_id=role_user.id),
            UserProfile(user_id=admin_user.id, full_name="QA Admin"),
            UserProfile(user_id=normal_user.id, full_name="QA User"),
            UserProfile(user_id=other_user.id, full_name="QA Victim", default_address="Địa chỉ bí mật"),
        ])

        r1 = Restaurant(
            name="Lẩu Bò Sài Gòn QA",
            description="Quán lẩu ngon Quận 1",
            address="11 Nguyễn Đình Chiểu, Quận 1, TP.HCM",
            cuisine_type="Lẩu",
            latitude=10.786,
            longitude=106.700,
            min_price=150000,
            max_price=300000,
            open_hours="08:00 - 23:00",
            avg_rating=4.6,
            total_reviews=12,
            status="active",
        )
        r_no_addr = Restaurant(
            name="Quán Ẩn Địa Chỉ QA",
            address=None,
            cuisine_type="Cơm",
            latitude=10.820,
            longitude=106.680,
            min_price=40000,
            max_price=80000,
            open_hours="00:00 - 23:59",
            status="active",
        )
        db.add_all([r1, r_no_addr])
        db.flush()
        db.add(RestaurantAmenity(restaurant_id=r1.id, has_parking=True, has_private_room=True))
        db.commit()

        yield db
    finally:
        db.close()
        reset_guest_chat_usage()


@pytest.fixture
def client(db_session):
    return TestClient(app)


def _auth_header(user: User) -> dict:
    token = create_access_token({"sub": str(user.id), "email": user.email})
    return {"Authorization": f"Bearer {token}"}


def test_qa_auth_admin_role_priority_and_invalid_inputs(client, db_session):
    res = client.post("/api/auth/login", json={"email": "qa_admin@foodai.vn", "password": "Admin@12345"})
    assert res.status_code == 200
    assert res.json().get("role") == "admin"

    bad_res = client.post("/api/auth/login", json={"email": "", "password": ""})
    assert bad_res.status_code in (400, 422)


def test_qa_profile_idor_and_unauthenticated_blocked(client, db_session):
    unauth = client.get("/api/users/profile")
    assert unauth.status_code == 401

    user = db_session.query(User).filter_by(email="qa_user@foodai.vn").first()
    victim = db_session.query(User).filter_by(email="qa_victim@foodai.vn").first()

    idor_get = client.get(f"/api/users/profile?user_id={victim.id}", headers=_auth_header(user))
    assert idor_get.status_code == 403

    idor_put = client.put(
        "/api/users/profile",
        json={"user_id": victim.id, "full_name": "Hacked Name"},
        headers=_auth_header(user),
    )
    assert idor_put.status_code == 403


def test_qa_ban_user_revokes_existing_token_immediately(client, db_session):
    admin = db_session.query(User).filter_by(email="qa_admin@foodai.vn").first()
    user = db_session.query(User).filter_by(email="qa_user@foodai.vn").first()
    user_headers = _auth_header(user)

    assert client.get("/api/users/profile", headers=user_headers).status_code == 200

    ban_res = client.patch(
        f"/api/admin/users/{user.id}/status",
        json={"status": "banned"},
        headers=_auth_header(admin),
    )
    assert ban_res.status_code == 200

    after_ban = client.get("/api/users/profile", headers=user_headers)
    assert after_ban.status_code == 401


def test_qa_guest_chat_limit_rejects_fake_bearer_token(client, db_session):
    fake_headers = {"Authorization": "Bearer fake_token_longer_than_10_chars", "X-Guest-Id": "qa-guest-1"}
    for i in range(3):
        r = client.post("/api/search/ai-recommend", json={"prompt": "Tìm quán lẩu Quận 1"}, headers=fake_headers)
        assert r.status_code == 200, f"Lượt {i+1} thất bại: {r.text}"

    blocked = client.post("/api/search/ai-recommend", json={"prompt": "Tìm quán lẩu Quận 1"}, headers=fake_headers)
    assert blocked.status_code == 403
    assert blocked.json()["detail"]["code"] == "GUEST_CHAT_LIMIT_REACHED"


def test_qa_restaurant_detail_open_status_and_admin_stats_null_address(client, db_session):
    admin = db_session.query(User).filter_by(email="qa_admin@foodai.vn").first()
    r1 = db_session.query(Restaurant).filter_by(name="Lẩu Bò Sài Gòn QA").first()

    detail = client.get(f"/api/restaurants/{r1.id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body.get("open_status_label") is not None

    stats = client.get("/api/admin/stats", headers=_auth_header(admin))
    assert stats.status_code == 200