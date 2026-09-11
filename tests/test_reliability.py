"""Confiabilidad: handler global de excepciones, y documentación explícita de
riesgos conocidos de "modo demo" (CORS abierto, sin enforcement de roles) que
QA_TEST_PLAN.md señala como decisiones de producto pendientes, no bugs a
corregir unilateralmente.
"""

from unittest.mock import AsyncMock

from app.routers import patients as patients_router


async def test_unhandled_exception_returns_sanitized_500(client, auth_headers, monkeypatch):
    """Si el driver de Mongo (u otro código) lanza una excepción no controlada,
    la respuesta no debe filtrar detalles internos (mensaje/traceback) y debe
    ser un 500 JSON con un body sanitizado, no un 500 crudo de Starlette."""

    async def boom(*args, **kwargs):
        raise RuntimeError("boom: pymongo.errors.OperationFailure detail leak")

    monkeypatch.setattr(patients_router, "_get_or_404", AsyncMock(side_effect=boom))

    response = await client.get("/patients/000000000000000000000000", headers=auth_headers)

    assert response.status_code == 500
    body = response.json()
    assert body == {"detail": "Error interno del servidor"}
    assert "boom" not in response.text
    assert "OperationFailure" not in response.text


async def test_any_authenticated_role_can_access_any_endpoint(client):
    """Comportamiento actual conocido (demo): el enum `Role` existe pero ningún router
    lo aplica; cualquier usuario autenticado (admin/dentist/staff) puede usar cualquier
    endpoint. QA_TEST_PLAN.md lo marca como hallazgo de seguridad de alto riesgo que
    requiere una decisión de producto explícita, no algo a "arreglar" de forma
    unilateral en esta tarea. Este test deja el comportamiento documentado y cubierto.
    """
    await client.post(
        "/auth/register",
        json={"username": "staffuser", "password": "clave123", "full_name": "Staff", "role": "staff"},
    )
    login = await client.post("/auth/login", data={"username": "staffuser", "password": "clave123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # Un usuario "staff" puede crear un odontólogo, dar de baja pacientes, etc. sin
    # ninguna restricción de rol: el backend no aplica `Role` en ningún endpoint.
    response = await client.post(
        "/dentists",
        json={"full_name": "Dr. Sin Restricción", "work_schedule": []},
        headers=headers,
    )
    assert response.status_code == 201


async def test_cors_allows_any_origin(client):
    """Comportamiento actual conocido (demo, ver comentario en app/main.py):
    CORS está configurado con `allow_origins=["*"]` + `allow_credentials=True`. Starlette,
    por espec de CORS, no puede responder literalmente "*" cuando se permiten credenciales,
    así que refleja el origin de la petición como permitido — en la práctica, cualquier
    origen arbitrario pasa. Documentado como riesgo alto en producción por QA_TEST_PLAN.md;
    requiere decisión de producto antes de restringirlo, no se cambia en esta tarea."""
    arbitrary_origin = "https://cualquier-origen-arbitrario.example"
    response = await client.options(
        "/patients",
        headers={
            "Origin": arbitrary_origin,
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.headers.get("access-control-allow-origin") == arbitrary_origin
    assert response.headers.get("access-control-allow-credentials") == "true"
