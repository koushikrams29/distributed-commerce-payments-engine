from uuid import uuid4

from fastapi.testclient import TestClient

from commerce_common.auth import Role, create_access_token

from app.core.config import settings

PASSWORD = "correct-horse-battery"


def _auth(role: Role) -> dict[str, str]:
    token = create_access_token(
        secret=settings.jwt_secret, user_id=uuid4(), role=role, expires_minutes=5
    )
    return {"Authorization": f"Bearer {token}"}


def test_admin_creates_a_shopper_who_can_log_in(client: TestClient) -> None:
    response = client.post(
        "/api/v1/users",
        json={"email": "Ananya.Rao@Traffic.Invalid", "password": PASSWORD},
        headers=_auth(Role.ADMIN),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "ananya.rao@traffic.invalid"
    assert body["role"] == "shopper"
    assert "password" not in body and "password_hash" not in body

    login = client.post(
        "/auth/login",
        data={"username": "ananya.rao@traffic.invalid", "password": PASSWORD},
    )
    assert login.status_code == 200


def test_duplicate_email_is_a_conflict(client: TestClient) -> None:
    payload = {"email": "dup@traffic.invalid", "password": PASSWORD}
    first = client.post("/api/v1/users", json=payload, headers=_auth(Role.ADMIN))
    second = client.post("/api/v1/users", json=payload, headers=_auth(Role.ADMIN))

    assert first.status_code == 201
    assert second.status_code == 409


def test_shopper_cannot_provision_accounts(client: TestClient) -> None:
    response = client.post(
        "/api/v1/users",
        json={"email": "sneaky@traffic.invalid", "password": PASSWORD},
        headers=_auth(Role.SHOPPER),
    )

    assert response.status_code == 403


def test_anonymous_request_is_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/v1/users",
        json={"email": "anon@traffic.invalid", "password": PASSWORD},
    )

    assert response.status_code == 401


def test_role_cannot_be_chosen_by_the_caller(client: TestClient) -> None:
    response = client.post(
        "/api/v1/users",
        json={"email": "wannabe@traffic.invalid", "password": PASSWORD, "role": "admin"},
        headers=_auth(Role.ADMIN),
    )

    assert response.status_code == 201
    assert response.json()["role"] == "shopper"


def test_short_password_is_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/v1/users",
        json={"email": "short@traffic.invalid", "password": "tooshort"},
        headers=_auth(Role.ADMIN),
    )

    assert response.status_code == 422
