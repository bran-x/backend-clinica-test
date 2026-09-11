"""Tests de /auth: register, login y /auth/me."""

from datetime import datetime, timedelta, timezone

from jose import jwt

from app.config import settings


async def test_register_creates_user(client):
    response = await client.post(
        "/auth/register",
        json={"username": "nuevo", "password": "secreto1", "full_name": "Nuevo Usuario", "role": "staff"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["username"] == "nuevo"
    assert body["role"] == "staff"
    assert "hashed_password" not in body


async def test_register_duplicate_username_returns_409(client):
    payload = {"username": "dup", "password": "secreto1", "full_name": "Dup", "role": "staff"}
    first = await client.post("/auth/register", json=payload)
    assert first.status_code == 201

    second = await client.post("/auth/register", json=payload)
    assert second.status_code == 409


async def test_register_open_registration_allows_any_role(client):
    """Comportamiento actual conocido (demo): cualquiera puede registrarse como admin.

    QA_TEST_PLAN.md lo marca como riesgo alto de escalación de privilegios que requiere
    una decisión de producto, no un bug obvio a corregir de forma unilateral. Este test
    documenta explícitamente el comportamiento vigente para que quede cubierto y visible
    en vez de ser un hueco de tests silencioso.
    """
    response = await client.post(
        "/auth/register",
        json={"username": "auto-admin", "password": "secreto1", "full_name": "Yo Mismo", "role": "admin"},
    )
    assert response.status_code == 201
    assert response.json()["role"] == "admin"


async def test_login_with_valid_credentials_returns_token(client):
    await client.post(
        "/auth/register",
        json={"username": "loginuser", "password": "clave123", "full_name": "Login User", "role": "staff"},
    )

    response = await client.post("/auth/login", data={"username": "loginuser", "password": "clave123"})

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]


async def test_login_with_invalid_password_returns_401(client):
    await client.post(
        "/auth/register",
        json={"username": "loginuser2", "password": "clave123", "full_name": "Login User", "role": "staff"},
    )

    response = await client.post("/auth/login", data={"username": "loginuser2", "password": "wrong"})

    assert response.status_code == 401


async def test_login_with_unknown_username_returns_401(client):
    response = await client.post("/auth/login", data={"username": "ghost", "password": "whatever"})
    assert response.status_code == 401


async def test_me_happy_path(client):
    await client.post(
        "/auth/register",
        json={"username": "meuser", "password": "clave123", "full_name": "Me User", "role": "staff"},
    )
    login = await client.post("/auth/login", data={"username": "meuser", "password": "clave123"})
    token = login.json()["access_token"]

    response = await client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json()["username"] == "meuser"


async def test_me_with_invalid_token_returns_401(client):
    response = await client.get("/auth/me", headers={"Authorization": "Bearer not-a-real-token"})
    assert response.status_code == 401


async def test_me_with_expired_token_returns_401(client):
    expired_payload = {"sub": "000000000000000000000000", "exp": datetime.now(timezone.utc) - timedelta(minutes=5)}
    expired_token = jwt.encode(expired_payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)

    response = await client.get("/auth/me", headers={"Authorization": f"Bearer {expired_token}"})

    assert response.status_code == 401


async def test_me_without_token_returns_401(client):
    response = await client.get("/auth/me")
    assert response.status_code == 401
