"""Tests de citas: el módulo de mayor riesgo de negocio (horarios + solapamiento).

Se prueban primero los helpers `_assert_within_schedule` y `_assert_no_overlap`
de forma unitaria (sin pasar por HTTP), cubriendo cruce de medianoche, huecos
de horario, solapamiento en el borde exacto y excepciones de fecha. Luego se
agregan pruebas de integración a través de la API para create/update/409.
"""

from datetime import datetime, timedelta, timezone

import pytest
from bson import ObjectId
from fastapi import HTTPException

from app.routers.appointments import _assert_no_overlap, _assert_within_schedule

MONDAY = datetime(2026, 9, 14)  # lunes
SUNDAY = datetime(2026, 9, 20)  # domingo, fuera del horario semanal configurado

WORK_SCHEDULE = [{"weekday": day, "start_time": "09:00:00", "end_time": "17:00:00"} for day in range(1, 6)]


def _dentist(schedule_exceptions=None) -> dict:
    return {
        "_id": ObjectId(),
        "full_name": "Dr. Test",
        "work_schedule": WORK_SCHEDULE,
        "schedule_exceptions": schedule_exceptions or [],
    }


# ---------- _assert_within_schedule ----------


def test_within_schedule_accepts_appointment_inside_slot():
    dentist = _dentist()
    starts_at = MONDAY.replace(hour=10)
    ends_at = MONDAY.replace(hour=10, minute=30)
    _assert_within_schedule(dentist, starts_at, ends_at)  # no debe lanzar


def test_within_schedule_rejects_midnight_crossing():
    dentist = _dentist()
    starts_at = MONDAY.replace(hour=23, minute=50)
    ends_at = starts_at + timedelta(minutes=30)  # cae al día siguiente

    with pytest.raises(HTTPException) as exc_info:
        _assert_within_schedule(dentist, starts_at, ends_at)
    assert exc_info.value.status_code == 409
    assert "medianoche" in exc_info.value.detail


def test_within_schedule_rejects_day_with_no_configured_slots():
    dentist = _dentist()
    starts_at = SUNDAY.replace(hour=10)
    ends_at = SUNDAY.replace(hour=10, minute=30)

    with pytest.raises(HTTPException) as exc_info:
        _assert_within_schedule(dentist, starts_at, ends_at)
    assert exc_info.value.status_code == 409


def test_within_schedule_accepts_exact_boundary_start_and_end():
    dentist = _dentist()
    starts_at = MONDAY.replace(hour=9, minute=0)
    ends_at = MONDAY.replace(hour=17, minute=0)
    _assert_within_schedule(dentist, starts_at, ends_at)  # límites inclusivos, no debe lanzar


def test_within_schedule_rejects_one_minute_past_closing_boundary():
    dentist = _dentist()
    starts_at = MONDAY.replace(hour=16, minute=45)
    ends_at = MONDAY.replace(hour=17, minute=1)

    with pytest.raises(HTTPException) as exc_info:
        _assert_within_schedule(dentist, starts_at, ends_at)
    assert exc_info.value.status_code == 409


def test_within_schedule_date_exception_blocks_even_if_weekday_normally_open():
    dentist = _dentist(
        schedule_exceptions=[{"date": "2026-09-14", "is_available": False, "reason": "Feriado"}]
    )
    starts_at = MONDAY.replace(hour=10)
    ends_at = MONDAY.replace(hour=10, minute=30)

    with pytest.raises(HTTPException) as exc_info:
        _assert_within_schedule(dentist, starts_at, ends_at)
    assert exc_info.value.status_code == 409
    assert "Feriado" in exc_info.value.detail


def test_within_schedule_date_exception_opens_a_normally_closed_day():
    dentist = _dentist(
        schedule_exceptions=[{"date": "2026-09-20", "is_available": True, "reason": "Guardia especial"}]
    )
    starts_at = SUNDAY.replace(hour=10)
    ends_at = SUNDAY.replace(hour=10, minute=30)

    _assert_within_schedule(dentist, starts_at, ends_at)  # no debe lanzar: excepción habilita el día


# ---------- _assert_no_overlap ----------


async def test_no_overlap_passes_when_no_other_appointments(db):
    dentist_id = ObjectId()
    await _assert_no_overlap(dentist_id, MONDAY.replace(hour=10), 30)  # no debe lanzar


async def test_no_overlap_detects_exact_overlap(db):
    dentist_id = ObjectId()
    await db.appointments.insert_one(
        {
            "dentist_id": dentist_id,
            "dentist_name": "Dr. Test",
            "starts_at": MONDAY.replace(hour=10),
            "duration_minutes": 30,
            "status": "scheduled",
        }
    )

    with pytest.raises(HTTPException) as exc_info:
        await _assert_no_overlap(dentist_id, MONDAY.replace(hour=10, minute=15), 30)
    assert exc_info.value.status_code == 409


async def test_no_overlap_allows_back_to_back_appointments_at_exact_boundary(db):
    """Una cita que termina justo cuando otra empieza no se considera solapamiento."""
    dentist_id = ObjectId()
    await db.appointments.insert_one(
        {
            "dentist_id": dentist_id,
            "dentist_name": "Dr. Test",
            "starts_at": MONDAY.replace(hour=9),
            "duration_minutes": 60,  # termina a las 10:00
            "status": "scheduled",
        }
    )

    await _assert_no_overlap(dentist_id, MONDAY.replace(hour=10), 30)  # empieza exactamente a las 10:00


async def test_no_overlap_ignores_cancelled_appointments(db):
    dentist_id = ObjectId()
    await db.appointments.insert_one(
        {
            "dentist_id": dentist_id,
            "dentist_name": "Dr. Test",
            "starts_at": MONDAY.replace(hour=10),
            "duration_minutes": 30,
            "status": "cancelled",
        }
    )

    await _assert_no_overlap(dentist_id, MONDAY.replace(hour=10, minute=10), 20)  # no debe lanzar


async def test_no_overlap_excludes_given_id(db):
    dentist_id = ObjectId()
    result = await db.appointments.insert_one(
        {
            "dentist_id": dentist_id,
            "dentist_name": "Dr. Test",
            "starts_at": MONDAY.replace(hour=10),
            "duration_minutes": 30,
            "status": "scheduled",
        }
    )

    # Actualizar la propia cita (mismo horario) no debe considerarse un choque consigo misma.
    await _assert_no_overlap(
        dentist_id, MONDAY.replace(hour=10), 30, exclude_id=result.inserted_id
    )


# ---------- Integración vía API ----------


async def test_create_appointment_success(client, auth_headers, seeded_patient, seeded_dentist):
    response = await client.post(
        "/appointments",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "starts_at": "2026-09-14T10:00:00",
            "duration_minutes": 30,
            "reason": "Limpieza dental",
        },
        headers=auth_headers,
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "scheduled"
    assert body["dentist_name"] == seeded_dentist["full_name"]


async def test_create_appointment_outside_schedule_returns_409(client, auth_headers, seeded_patient, seeded_dentist):
    response = await client.post(
        "/appointments",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "starts_at": "2026-09-20T10:00:00",  # domingo, sin horario configurado
            "duration_minutes": 30,
            "reason": "Limpieza dental",
        },
        headers=auth_headers,
    )
    assert response.status_code == 409


async def test_create_appointment_conflict_returns_409(client, auth_headers, seeded_patient, seeded_dentist):
    payload = {
        "patient_id": str(seeded_patient["_id"]),
        "dentist_id": str(seeded_dentist["_id"]),
        "starts_at": "2026-09-14T10:00:00",
        "duration_minutes": 30,
        "reason": "Limpieza dental",
    }
    first = await client.post("/appointments", json=payload, headers=auth_headers)
    assert first.status_code == 201

    second = await client.post(
        "/appointments",
        json={**payload, "starts_at": "2026-09-14T10:15:00"},
        headers=auth_headers,
    )
    assert second.status_code == 409


async def test_update_appointment_revalidates_overlap(client, auth_headers, seeded_patient, seeded_dentist):
    first = await client.post(
        "/appointments",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "starts_at": "2026-09-14T10:00:00",
            "duration_minutes": 30,
            "reason": "Cita 1",
        },
        headers=auth_headers,
    )
    second = await client.post(
        "/appointments",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "starts_at": "2026-09-14T11:00:00",
            "duration_minutes": 30,
            "reason": "Cita 2",
        },
        headers=auth_headers,
    )
    assert first.status_code == 201 and second.status_code == 201

    # Mover la segunda cita para que choque con la primera.
    response = await client.put(
        f"/appointments/{second.json()['id']}",
        json={"starts_at": "2026-09-14T10:15:00"},
        headers=auth_headers,
    )
    assert response.status_code == 409


async def test_get_appointment_by_id(client, auth_headers, seeded_patient, seeded_dentist):
    created = await client.post(
        "/appointments",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "starts_at": "2026-09-14T10:00:00",
            "duration_minutes": 30,
            "reason": "Limpieza dental",
        },
        headers=auth_headers,
    )
    appointment_id = created.json()["id"]

    response = await client.get(f"/appointments/{appointment_id}", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["id"] == appointment_id


async def test_list_appointments_filters_by_patient_dentist_status_and_date_range(
    client, auth_headers, seeded_patient, seeded_dentist
):
    await client.post(
        "/appointments",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "starts_at": "2026-09-14T10:00:00",
            "duration_minutes": 30,
            "reason": "Limpieza dental",
        },
        headers=auth_headers,
    )

    response = await client.get(
        "/appointments",
        params={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "status": "scheduled",
            "date_from": "2026-09-01T00:00:00",
            "date_to": "2026-09-30T00:00:00",
        },
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert len(response.json()) == 1


async def test_list_appointments_with_malformed_dentist_id_returns_404(client, auth_headers):
    response = await client.get("/appointments", params={"dentist_id": "not-an-object-id"}, headers=auth_headers)
    assert response.status_code == 404


async def test_update_appointment_changing_dentist_revalidates_schedule(
    client, auth_headers, db, seeded_patient, seeded_dentist
):
    from datetime import datetime

    other_dentist = await db.dentists.insert_one(
        {
            "full_name": "Dra. Otra",
            "license_number": None,
            "specialties": [],
            "color_hex": None,
            "bio": None,
            "work_schedule": [
                {"weekday": day, "start_time": "09:00:00", "end_time": "17:00:00"} for day in range(1, 6)
            ],
            "schedule_exceptions": [],
            "is_active": True,
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }
    )

    created = await client.post(
        "/appointments",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "starts_at": "2026-09-14T10:00:00",
            "duration_minutes": 30,
            "reason": "Limpieza dental",
        },
        headers=auth_headers,
    )
    appointment_id = created.json()["id"]

    response = await client.put(
        f"/appointments/{appointment_id}",
        json={"dentist_id": str(other_dentist.inserted_id)},
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert response.json()["dentist_name"] == "Dra. Otra"


async def test_update_appointment_to_cancelled_skips_schedule_revalidation(
    client, auth_headers, seeded_patient, seeded_dentist
):
    created = await client.post(
        "/appointments",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "starts_at": "2026-09-14T10:00:00",
            "duration_minutes": 30,
            "reason": "Limpieza dental",
        },
        headers=auth_headers,
    )
    appointment_id = created.json()["id"]

    response = await client.put(
        f"/appointments/{appointment_id}",
        json={"status": "cancelled"},
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"


async def test_update_status_endpoint(client, auth_headers, seeded_patient, seeded_dentist):
    created = await client.post(
        "/appointments",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "starts_at": "2026-09-14T10:00:00",
            "duration_minutes": 30,
            "reason": "Limpieza dental",
        },
        headers=auth_headers,
    )
    appointment_id = created.json()["id"]

    response = await client.patch(
        f"/appointments/{appointment_id}/status", json={"status": "completed"}, headers=auth_headers
    )
    assert response.status_code == 200
    assert response.json()["status"] == "completed"


async def test_delete_appointment(client, auth_headers, seeded_patient, seeded_dentist):
    created = await client.post(
        "/appointments",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "starts_at": "2026-09-14T10:00:00",
            "duration_minutes": 30,
            "reason": "Limpieza dental",
        },
        headers=auth_headers,
    )
    appointment_id = created.json()["id"]

    response = await client.delete(f"/appointments/{appointment_id}", headers=auth_headers)
    assert response.status_code == 204

    follow_up = await client.get(f"/appointments/{appointment_id}", headers=auth_headers)
    assert follow_up.status_code == 404


async def test_create_appointment_with_inactive_dentist_returns_409(
    client, auth_headers, db, seeded_patient, seeded_dentist
):
    await db.dentists.update_one({"_id": seeded_dentist["_id"]}, {"$set": {"is_active": False}})

    response = await client.post(
        "/appointments",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "starts_at": "2026-09-14T10:00:00",
            "duration_minutes": 30,
            "reason": "Limpieza dental",
        },
        headers=auth_headers,
    )
    assert response.status_code == 409


async def test_create_appointment_with_unknown_patient_returns_404(client, auth_headers, seeded_dentist):
    response = await client.post(
        "/appointments",
        json={
            "patient_id": "000000000000000000000000",
            "dentist_id": str(seeded_dentist["_id"]),
            "starts_at": "2026-09-14T10:00:00",
            "duration_minutes": 30,
            "reason": "Limpieza dental",
        },
        headers=auth_headers,
    )
    assert response.status_code == 404
