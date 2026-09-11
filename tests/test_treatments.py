"""Tests del catálogo de tratamientos.

Incluye la prueba de la corrección de un bug de integridad referencial:
antes, borrar un tratamiento no verificaba si algún plan de tratamiento lo
referenciaba en sus items, dejando referencias huérfanas (a diferencia de
`dentists`, que sí bloquea el borrado si hay citas activas). Ahora se aplica
el mismo patrón: 409 si el tratamiento está referenciado.
"""

from datetime import datetime, timezone


def _treatment_payload() -> dict:
    return {
        "category": "Preventivo",
        "code": "D9999",
        "name": "Tratamiento de prueba",
        "default_price": 50.0,
    }


async def test_create_treatment(client, auth_headers):
    response = await client.post("/treatments", json=_treatment_payload(), headers=auth_headers)
    assert response.status_code == 201
    assert response.json()["is_active"] is True


async def test_get_treatment_not_found_returns_404(client, auth_headers):
    response = await client.get("/treatments/000000000000000000000000", headers=auth_headers)
    assert response.status_code == 404


async def test_update_treatment(client, auth_headers, seeded_treatment):
    response = await client.put(
        f"/treatments/{seeded_treatment['_id']}", json={"default_price": 999.0}, headers=auth_headers
    )
    assert response.status_code == 200
    assert response.json()["default_price"] == 999.0


async def test_delete_treatment_without_references_succeeds(client, auth_headers, seeded_treatment):
    response = await client.delete(f"/treatments/{seeded_treatment['_id']}", headers=auth_headers)
    assert response.status_code == 204


async def test_delete_treatment_referenced_by_treatment_plan_is_blocked(
    client, auth_headers, db, seeded_treatment, seeded_patient, seeded_dentist
):
    """Reproduce el escenario del QA_TEST_PLAN.md: un plan de tratamiento referencia
    el tratamiento en un item; el borrado debe rechazarse con 409 en vez de dejar
    la referencia huérfana."""
    await db.treatment_plans.insert_one(
        {
            "patient_id": seeded_patient["_id"],
            "dentist_id": seeded_dentist["_id"],
            "title": "Plan con referencia",
            "items": [
                {
                    "treatment_id": str(seeded_treatment["_id"]),
                    "tooth_fdi": None,
                    "quantity": 1,
                    "unit_price": seeded_treatment["default_price"],
                    "status": "pending",
                }
            ],
            "status": "proposed",
            "total_estimated": seeded_treatment["default_price"],
            "created_at": datetime.now(timezone.utc),
        }
    )

    response = await client.delete(f"/treatments/{seeded_treatment['_id']}", headers=auth_headers)

    assert response.status_code == 409
    # El tratamiento sigue existiendo: el borrado fue efectivamente bloqueado.
    still_there = await db.treatments.find_one({"_id": seeded_treatment["_id"]})
    assert still_there is not None


async def test_update_treatment_with_no_fields_returns_400(client, auth_headers, seeded_treatment):
    response = await client.put(f"/treatments/{seeded_treatment['_id']}", json={}, headers=auth_headers)
    assert response.status_code == 400


async def test_list_treatments_filters_by_query_category_and_active_flag(client, auth_headers, seeded_treatment):
    response = await client.get(
        "/treatments",
        params={"q": seeded_treatment["name"], "category": seeded_treatment["category"], "is_active": True},
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert any(t["id"] == str(seeded_treatment["_id"]) for t in response.json())
