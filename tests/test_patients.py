"""Tests de CRUD de pacientes: duplicados, 404, y borrado en cascada."""

from datetime import datetime, timezone


def _patient_payload(document_id: str = "99999999") -> dict:
    return {
        "first_name": "Test",
        "last_name": "User",
        "document_id": document_id,
        "email": "test@example.com",
        "phone": "+51 900000000",
    }


async def test_create_patient(client, auth_headers):
    response = await client.post("/patients", json=_patient_payload(), headers=auth_headers)
    assert response.status_code == 201
    body = response.json()
    assert body["document_id"] == "99999999"
    assert "id" in body


async def test_create_patient_duplicate_document_id_returns_409(client, auth_headers):
    payload = _patient_payload("11112222")
    first = await client.post("/patients", json=payload, headers=auth_headers)
    assert first.status_code == 201

    second = await client.post("/patients", json=payload, headers=auth_headers)
    assert second.status_code == 409


async def test_get_patient_not_found_returns_404(client, auth_headers):
    response = await client.get("/patients/000000000000000000000000", headers=auth_headers)
    assert response.status_code == 404


async def test_get_patient_with_malformed_id_returns_404(client, auth_headers):
    response = await client.get("/patients/not-an-object-id", headers=auth_headers)
    assert response.status_code == 404


async def test_update_patient(client, auth_headers, seeded_patient):
    patient_id = str(seeded_patient["_id"])
    response = await client.put(
        f"/patients/{patient_id}", json={"phone": "+51 911111111"}, headers=auth_headers
    )
    assert response.status_code == 200
    assert response.json()["phone"] == "+51 911111111"


async def test_update_patient_with_no_fields_returns_400(client, auth_headers, seeded_patient):
    patient_id = str(seeded_patient["_id"])
    response = await client.put(f"/patients/{patient_id}", json={}, headers=auth_headers)
    assert response.status_code == 400


async def test_update_patient_duplicate_document_id_returns_409(client, auth_headers, db, seeded_patient):
    other = await client.post("/patients", json=_patient_payload("55556666"), headers=auth_headers)
    assert other.status_code == 201

    patient_id = str(seeded_patient["_id"])
    response = await client.put(
        f"/patients/{patient_id}", json={"document_id": "55556666"}, headers=auth_headers
    )
    assert response.status_code == 409


async def test_delete_patient_cascades_to_related_collections(client, auth_headers, db, seeded_patient, seeded_dentist):
    patient_id = seeded_patient["_id"]
    now = datetime.now(timezone.utc)

    await db.appointments.insert_one(
        {
            "patient_id": patient_id,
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
    await db.clinical_records.insert_one(
        {
            "patient_id": patient_id,
            "dentist_id": seeded_dentist["_id"],
            "appointment_id": None,
            "chief_complaint": None,
            "diagnosis": None,
            "notes": None,
            "odontogram_entries": [],
            "created_at": now,
        }
    )
    await db.treatment_plans.insert_one(
        {
            "patient_id": patient_id,
            "dentist_id": seeded_dentist["_id"],
            "title": "Plan",
            "items": [],
            "status": "proposed",
            "total_estimated": 0,
            "created_at": now,
        }
    )

    response = await client.delete(f"/patients/{patient_id}", headers=auth_headers)
    assert response.status_code == 204

    assert await db.patients.find_one({"_id": patient_id}) is None
    assert await db.appointments.find_one({"patient_id": patient_id}) is None
    assert await db.clinical_records.find_one({"patient_id": patient_id}) is None
    assert await db.treatment_plans.find_one({"patient_id": patient_id}) is None


async def test_delete_patient_not_found_returns_404(client, auth_headers):
    response = await client.delete("/patients/000000000000000000000000", headers=auth_headers)
    assert response.status_code == 404


async def test_patients_endpoints_require_authentication(client):
    response = await client.get("/patients")
    assert response.status_code == 401


async def test_list_patients_search_by_query(client, auth_headers, seeded_patient):
    response = await client.get("/patients", params={"q": seeded_patient["last_name"]}, headers=auth_headers)
    assert response.status_code == 200
    results = response.json()
    assert any(p["id"] == str(seeded_patient["_id"]) for p in results)
