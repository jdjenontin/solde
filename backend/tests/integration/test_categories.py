from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.security import hash_password
from app.models.enums import UserRole
from app.models.user import User

_ADMIN_EMAIL = "admin@example.com"
_ADMIN_PASSWORD = "adminpass1"


def _make_admin(session: Session) -> User:
    user = User(
        email=_ADMIN_EMAIL, password_hash=hash_password(_ADMIN_PASSWORD), role=UserRole.ADMIN
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def _login(client: TestClient, *, email: str, password: str) -> None:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200


def _signup_member(client: TestClient, session: Session, *, email: str, password: str) -> None:
    """Creates the member via `POST /users` as an admin actor so CAT-4's
    default-category seeding — wired into `auth_service.create_user`, the
    real user-creation path — actually fires, then logs in as that member."""
    _make_admin(session)
    _login(client, email=_ADMIN_EMAIL, password=_ADMIN_PASSWORD)
    response = client.post("/api/v1/users", json={"email": email, "password": password})
    assert response.status_code == 201
    _login(client, email=email, password=password)


def test_new_user_has_seeded_default_category_tree(client: TestClient, session: Session) -> None:
    _signup_member(client, session, email="alice@example.com", password="s3cret!!")

    response = client.get("/api/v1/categories")
    assert response.status_code == 200
    categories = response.json()

    names = {c["name"] for c in categories}
    assert "Revenus" in names
    assert "Alimentation" in names
    assert "Courses" in names

    groceries = next(c for c in categories if c["name"] == "Courses")
    alimentation = next(c for c in categories if c["name"] == "Alimentation")
    assert groceries["parent_id"] == alimentation["id"]
    assert alimentation["parent_id"] is None


def test_create_category_under_parent(client: TestClient, session: Session) -> None:
    _signup_member(client, session, email="bob@example.com", password="s3cret!!")

    groups = client.get("/api/v1/categories").json()
    logement = next(c for c in groups if c["name"] == "Logement")

    response = client.post(
        "/api/v1/categories",
        json={"name": "Assurance habitation", "type": "EXPENSE", "parent_id": logement["id"]},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["parent_id"] == logement["id"]


def test_create_category_rejects_type_mismatch_with_parent(
    client: TestClient, session: Session
) -> None:
    _signup_member(client, session, email="carol@example.com", password="s3cret!!")

    groups = client.get("/api/v1/categories").json()
    revenus = next(c for c in groups if c["name"] == "Revenus")

    response = client.post(
        "/api/v1/categories",
        json={"name": "Loisirs divers", "type": "EXPENSE", "parent_id": revenus["id"]},
    )
    assert response.status_code == 422


def test_create_category_rejects_three_level_nesting(
    client: TestClient, session: Session
) -> None:
    _signup_member(client, session, email="dave@example.com", password="s3cret!!")

    categories = client.get("/api/v1/categories").json()
    groceries = next(c for c in categories if c["name"] == "Courses")

    response = client.post(
        "/api/v1/categories",
        json={"name": "Bio", "type": "EXPENSE", "parent_id": groceries["id"]},
    )
    assert response.status_code == 422


def test_update_category_renames_and_toggles_rollover(
    client: TestClient, session: Session
) -> None:
    _signup_member(client, session, email="erin@example.com", password="s3cret!!")

    categories = client.get("/api/v1/categories").json()
    groceries = next(c for c in categories if c["name"] == "Courses")

    response = client.patch(
        f"/api/v1/categories/{groceries['id']}",
        json={"name": "Courses alimentaires", "rollover_enabled": True},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Courses alimentaires"
    assert body["rollover_enabled"] is True


def test_reparent_group_with_children_is_rejected(
    client: TestClient, session: Session
) -> None:
    _signup_member(client, session, email="frank@example.com", password="s3cret!!")

    categories = client.get("/api/v1/categories").json()
    alimentation = next(c for c in categories if c["name"] == "Alimentation")
    logement = next(c for c in categories if c["name"] == "Logement")

    response = client.patch(
        f"/api/v1/categories/{alimentation['id']}",
        json={"parent_id": logement["id"]},
    )
    assert response.status_code == 422


def test_archive_category_excludes_from_default_list(
    client: TestClient, session: Session
) -> None:
    _signup_member(client, session, email="gina@example.com", password="s3cret!!")

    categories = client.get("/api/v1/categories").json()
    groceries = next(c for c in categories if c["name"] == "Courses")

    archive_response = client.patch(f"/api/v1/categories/{groceries['id']}", json={"is_archived": True})
    assert archive_response.status_code == 200
    assert archive_response.json()["is_archived"] is True

    active = client.get("/api/v1/categories").json()
    assert groceries["id"] not in {c["id"] for c in active}

    with_archived = client.get("/api/v1/categories", params={"include_archived": "true"}).json()
    assert groceries["id"] in {c["id"] for c in with_archived}


def test_categories_are_scoped_per_user(client: TestClient, session: Session) -> None:
    _signup_member(client, session, email="henri@example.com", password="s3cret!!")
    henri_categories = client.get("/api/v1/categories").json()
    henri_category_id = henri_categories[0]["id"]

    _login(client, email=_ADMIN_EMAIL, password=_ADMIN_PASSWORD)
    create_response = client.post(
        "/api/v1/users", json={"email": "iris@example.com", "password": "s3cret!!"}
    )
    assert create_response.status_code == 201
    _login(client, email="iris@example.com", password="s3cret!!")

    iris_category_ids = {c["id"] for c in client.get("/api/v1/categories").json()}
    assert henri_category_id not in iris_category_ids
