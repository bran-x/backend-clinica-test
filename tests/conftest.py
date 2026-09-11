"""Fixtures compartidos para toda la suite.

Estrategia de aislamiento de Mongo: en lugar de una instancia real de MongoDB,
usamos `mongomock-motor`, que expone una API compatible con
`motor.motor_asyncio.AsyncIOMotorClient` (incluye `find_one_and_update`,
`create_index`, cursores async, etc.) sobre un backend en memoria. Esto hace
la suite rápida y determinista sin depender de Docker/red, a costa de no
cubrir el 100% de las particularidades de Mongo real (p. ej. algunos
operadores de agregación exóticos). Para este proyecto el trade-off es
aceptable: la app no usa pipelines de agregación complejos, y la carga de
trabajo de negocio (horarios, solapamientos, cascadas) se ejerce igual.

`app.database.get_db()` resuelve la conexión llamando a `get_client()`, que a
su vez lee el global `client` del módulo `app.database`. Sobreescribiendo ese
global (y la función `get_client`) antes de cada test, todos los routers
—que importan `get_db` de `app.database`— quedan apuntando al mock, sin
necesitar tocar cada router individualmente.
"""

from typing import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

# Reutilizamos los datos de ejemplo de seed.py en vez de duplicarlos aquí.
import seed  # noqa: E402  (después de configurar sys.path vía pyproject pythonpath)
from app import database
from app.main import app
from app.security import hash_password


@pytest.fixture(autouse=True)
def _mock_mongo(monkeypatch: pytest.MonkeyPatch) -> AsyncMongoMockClient:
    """Sustituye el cliente de Mongo real por un mock en memoria para cada test."""
    mock_client = AsyncMongoMockClient()
    monkeypatch.setattr(database, "client", mock_client)
    monkeypatch.setattr(database, "get_client", lambda: mock_client)
    return mock_client


@pytest_asyncio.fixture
async def db(_mock_mongo: AsyncMongoMockClient):
    """La base de datos de prueba, con los mismos índices que crea la app al arrancar
    (importante: el índice único de `document_id` es lo que produce el 409 real)."""
    await database.create_indexes()
    return database.get_db()


@pytest_asyncio.fixture
async def client(db) -> AsyncIterator[AsyncClient]:
    """Cliente HTTP async contra la app FastAPI, sin levantar un servidor real.

    `raise_app_exceptions=False` para que una excepción no controlada se traduzca en la
    respuesta 500 que produce nuestro exception handler global (ver app/main.py), en vez
    de propagarse como excepción de Python hasta el test (que es como httpx la trata por
    defecto, pensado para depurar, no para probar el comportamiento real de la API).
    """
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def admin_user(db):
    """Crea un usuario admin directamente en la colección (reutiliza el hashing de seed.py)."""
    doc = {
        "username": "admin",
        "hashed_password": hash_password("admin123"),
        "full_name": "Administrador Demo",
        "role": "admin",
    }
    result = await db.users.insert_one(doc)
    doc["_id"] = result.inserted_id
    return doc


@pytest_asyncio.fixture
async def auth_headers(client: AsyncClient, admin_user) -> dict[str, str]:
    """Headers `Authorization` con un token válido para `admin_user`."""
    response = await client.post(
        "/auth/login",
        data={"username": "admin", "password": "admin123"},
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def seeded_patient(db):
    """Un paciente construido a partir de la primera entrada de `seed.PATIENTS`."""
    from datetime import datetime, timezone

    first, last, doc_id, email, phone, birth = seed.PATIENTS[0]
    now = datetime.now(timezone.utc)
    doc = {
        "first_name": first,
        "last_name": last,
        "document_id": doc_id,
        "email": email,
        "phone": phone,
        "birth_date": birth,
        "notes": None,
        "created_at": now,
        "updated_at": now,
    }
    result = await db.patients.insert_one(doc)
    doc["_id"] = result.inserted_id
    return doc


@pytest_asyncio.fixture
async def seeded_dentist(db):
    """Un odontólogo construido a partir de la primera entrada de `seed.DENTISTS`."""
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    doc = {
        **seed.DENTISTS[0],
        "schedule_exceptions": [],
        "is_active": True,
        "created_at": now,
        "updated_at": now,
    }
    result = await db.dentists.insert_one(doc)
    doc["_id"] = result.inserted_id
    return doc


@pytest_asyncio.fixture
async def seeded_treatment(db):
    """Un tratamiento construido a partir de la primera entrada de `seed.TREATMENTS`."""
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    doc = {**seed.TREATMENTS[0], "is_active": True, "created_at": now}
    result = await db.treatments.insert_one(doc)
    doc["_id"] = result.inserted_id
    return doc
