"""GET /health: debe reflejar el estado real de Mongo en el status HTTP.

Bug corregido: antes siempre devolvía 200 aunque el ping a Mongo fallara
(el error solo quedaba embebido en el body), lo que generaba falsos
positivos en cualquier monitoreo basado en status code. Ahora un ping fallido
responde 503 con `{"status": "error", "database": "error: ..."}`.
"""

from unittest.mock import AsyncMock, MagicMock

from app import main as main_module


async def test_health_ok(client):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


async def test_health_reports_503_when_mongo_ping_fails(client, monkeypatch):
    failing_client = MagicMock()
    failing_client.admin.command = AsyncMock(side_effect=RuntimeError("connection refused"))
    monkeypatch.setattr(main_module, "get_client", lambda: failing_client)

    response = await client.get("/health")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "error"
    assert "connection refused" in body["database"]
