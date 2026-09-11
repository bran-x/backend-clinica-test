"""Tests de historia clínica: notación FDI del odontograma y vínculo opcional a cita."""


async def test_create_clinical_record_with_valid_fdi_entries(client, auth_headers, seeded_patient, seeded_dentist):
    response = await client.post(
        "/clinical-records",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "chief_complaint": "Dolor",
            "odontogram_entries": [
                {"tooth_fdi": "11", "surface": "oclusal", "condition": "caries"},
                {"tooth_fdi": "48", "condition": "sano"},
            ],
        },
        headers=auth_headers,
    )
    assert response.status_code == 201
    body = response.json()
    assert len(body["odontogram_entries"]) == 2
    assert body["appointment_id"] is None


async def test_create_clinical_record_rejects_invalid_fdi_tooth_code(
    client, auth_headers, seeded_patient, seeded_dentist
):
    """`tooth_fdi` exige exactamente 2 caracteres (min_length=2, max_length=2 en el modelo)."""
    response = await client.post(
        "/clinical-records",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "odontogram_entries": [{"tooth_fdi": "1", "condition": "caries"}],
        },
        headers=auth_headers,
    )
    assert response.status_code == 422


async def test_create_clinical_record_with_valid_appointment_id(
    client, auth_headers, db, seeded_patient, seeded_dentist
):
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    appointment = await db.appointments.insert_one(
        {
            "patient_id": seeded_patient["_id"],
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

    response = await client.post(
        "/clinical-records",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "appointment_id": str(appointment.inserted_id),
        },
        headers=auth_headers,
    )
    assert response.status_code == 201
    assert response.json()["appointment_id"] == str(appointment.inserted_id)


async def test_create_clinical_record_with_nonexistent_appointment_id_returns_404(
    client, auth_headers, seeded_patient, seeded_dentist
):
    response = await client.post(
        "/clinical-records",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "appointment_id": "000000000000000000000000",
        },
        headers=auth_headers,
    )
    assert response.status_code == 404


async def test_get_clinical_record_not_found_returns_404(client, auth_headers):
    response = await client.get("/clinical-records/000000000000000000000000", headers=auth_headers)
    assert response.status_code == 404


async def test_update_clinical_record_replaces_odontogram_entries(client, auth_headers, seeded_patient, seeded_dentist):
    create = await client.post(
        "/clinical-records",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "odontogram_entries": [{"tooth_fdi": "11", "condition": "caries"}],
        },
        headers=auth_headers,
    )
    record_id = create.json()["id"]

    response = await client.put(
        f"/clinical-records/{record_id}",
        json={"odontogram_entries": [{"tooth_fdi": "21", "condition": "sano"}]},
        headers=auth_headers,
    )
    assert response.status_code == 200
    entries = response.json()["odontogram_entries"]
    assert len(entries) == 1
    assert entries[0]["tooth_fdi"] == "21"


async def test_delete_clinical_record(client, auth_headers, seeded_patient, seeded_dentist):
    create = await client.post(
        "/clinical-records",
        json={"patient_id": str(seeded_patient["_id"]), "dentist_id": str(seeded_dentist["_id"])},
        headers=auth_headers,
    )
    record_id = create.json()["id"]

    response = await client.delete(f"/clinical-records/{record_id}", headers=auth_headers)
    assert response.status_code == 204

    follow_up = await client.get(f"/clinical-records/{record_id}", headers=auth_headers)
    assert follow_up.status_code == 404


async def test_list_clinical_records_filters_by_patient_and_dentist(
    client, auth_headers, seeded_patient, seeded_dentist
):
    await client.post(
        "/clinical-records",
        json={"patient_id": str(seeded_patient["_id"]), "dentist_id": str(seeded_dentist["_id"])},
        headers=auth_headers,
    )

    response = await client.get(
        "/clinical-records",
        params={"patient_id": str(seeded_patient["_id"]), "dentist_id": str(seeded_dentist["_id"])},
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert len(response.json()) == 1


async def test_update_clinical_record_with_no_fields_returns_400(client, auth_headers, seeded_patient, seeded_dentist):
    create = await client.post(
        "/clinical-records",
        json={"patient_id": str(seeded_patient["_id"]), "dentist_id": str(seeded_dentist["_id"])},
        headers=auth_headers,
    )
    record_id = create.json()["id"]

    response = await client.put(f"/clinical-records/{record_id}", json={}, headers=auth_headers)
    assert response.status_code == 400
