"""Tests de CRUD de odontólogos: propagación de full_name y protección de borrado."""

from datetime import datetime, timezone


def _dentist_payload() -> dict:
    return {
        "full_name": "Dr. Nuevo",
        "license_number": "COP-99999",
        "specialties": ["Ortodoncia"],
        "work_schedule": [{"weekday": 1, "start_time": "09:00:00", "end_time": "17:00:00"}],
    }


async def test_create_dentist(client, auth_headers):
    response = await client.post("/dentists", json=_dentist_payload(), headers=auth_headers)
    assert response.status_code == 201
    assert response.json()["is_active"] is True


async def test_get_dentist_not_found_returns_404(client, auth_headers):
    response = await client.get("/dentists/000000000000000000000000", headers=auth_headers)
    assert response.status_code == 404


async def test_update_dentist_full_name_propagates_to_appointments(client, auth_headers, db, seeded_dentist):
    dentist_id = seeded_dentist["_id"]
    now = datetime.now(timezone.utc)
    await db.appointments.insert_one(
        {
            "patient_id": "irrelevant",
            "dentist_id": dentist_id,
            "dentist_name": seeded_dentist["full_name"],
            "starts_at": datetime(2026, 9, 14, 10, 0),
            "duration_minutes": 30,
            "reason": "Control",
            "status": "scheduled",
            "created_at": now,
            "updated_at": now,
        }
    )

    response = await client.put(
        f"/dentists/{dentist_id}", json={"full_name": "Dr. Renombrado"}, headers=auth_headers
    )
    assert response.status_code == 200
    assert response.json()["full_name"] == "Dr. Renombrado"

    appointment = await db.appointments.find_one({"dentist_id": dentist_id})
    assert appointment["dentist_name"] == "Dr. Renombrado"


async def test_update_dentist_with_no_fields_returns_400(client, auth_headers, seeded_dentist):
    response = await client.put(f"/dentists/{seeded_dentist['_id']}", json={}, headers=auth_headers)
    assert response.status_code == 400


async def test_delete_dentist_blocked_when_active_appointments_exist(client, auth_headers, db, seeded_dentist):
    now = datetime.now(timezone.utc)
    await db.appointments.insert_one(
        {
            "patient_id": "irrelevant",
            "dentist_id": seeded_dentist["_id"],
            "dentist_name": seeded_dentist["full_name"],
            "starts_at": datetime(2026, 9, 14, 10, 0),
            "duration_minutes": 30,
            "reason": "Control",
            "status": "scheduled",
            "created_at": now,
            "updated_at": now,
        }
    )

    response = await client.delete(f"/dentists/{seeded_dentist['_id']}", headers=auth_headers)
    assert response.status_code == 409


async def test_delete_dentist_allowed_when_only_cancelled_appointments_exist(
    client, auth_headers, db, seeded_dentist
):
    now = datetime.now(timezone.utc)
    await db.appointments.insert_one(
        {
            "patient_id": "irrelevant",
            "dentist_id": seeded_dentist["_id"],
            "dentist_name": seeded_dentist["full_name"],
            "starts_at": datetime(2026, 9, 14, 10, 0),
            "duration_minutes": 30,
            "reason": "Control",
            "status": "cancelled",
            "created_at": now,
            "updated_at": now,
        }
    )

    response = await client.delete(f"/dentists/{seeded_dentist['_id']}", headers=auth_headers)
    assert response.status_code == 204


async def test_delete_dentist_without_appointments_succeeds(client, auth_headers, seeded_dentist):
    response = await client.delete(f"/dentists/{seeded_dentist['_id']}", headers=auth_headers)
    assert response.status_code == 204


async def test_list_dentists_filters_by_query_and_active_flag(client, auth_headers, seeded_dentist):
    response = await client.get(
        "/dentists",
        params={"q": seeded_dentist["full_name"], "is_active": True},
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert any(d["id"] == str(seeded_dentist["_id"]) for d in response.json())
