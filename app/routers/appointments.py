from datetime import datetime, time, timedelta, timezone
from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from ..database import get_db
from ..models import (
    AppointmentCreate,
    AppointmentOut,
    AppointmentStatus,
    AppointmentStatusUpdate,
    AppointmentUpdate,
    serialize,
    to_object_id,
)
from ..security import get_current_user

router = APIRouter(
    prefix="/appointments",
    tags=["Citas"],
    dependencies=[Depends(get_current_user)],
)


async def _get_or_404(appointment_id: str) -> dict[str, Any]:
    oid = to_object_id(appointment_id)
    doc = await get_db().appointments.find_one({"_id": oid}) if oid else None
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cita no encontrada")
    return doc


async def _patient_or_404(patient_id: str) -> ObjectId:
    oid = to_object_id(patient_id)
    if oid is None or await get_db().patients.find_one({"_id": oid}) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe un paciente con id '{patient_id}'",
        )
    return oid


async def _dentist_or_404(dentist_id: str) -> dict[str, Any]:
    oid = to_object_id(dentist_id)
    doc = await get_db().dentists.find_one({"_id": oid}) if oid else None
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe un odontólogo con id '{dentist_id}'",
        )
    if not doc.get("is_active", True):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{doc['full_name']} está inactivo y no puede recibir citas",
        )
    return doc


def _parse_time(value: str) -> time:
    return time.fromisoformat(value)


def _assert_within_schedule(dentist: dict[str, Any], starts_at: datetime, ends_at: datetime) -> None:
    """Valida la cita contra el horario recurrente del dentista y sus excepciones puntuales."""
    if starts_at.date() != ends_at.date():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La cita no puede cruzar la medianoche",
        )

    day_str = starts_at.date().isoformat()
    exception = next(
        (exc for exc in dentist.get("schedule_exceptions", []) if exc.get("date") == day_str),
        None,
    )
    if exception is not None:
        if not exception.get("is_available", False):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"{dentist['full_name']} no atiende el {day_str}"
                f" ({exception.get('reason') or 'día no disponible'})",
            )
        return

    weekday = (starts_at.weekday() + 1) % 7  # 0=domingo .. 6=sábado
    slots = [slot for slot in dentist.get("work_schedule", []) if slot.get("weekday") == weekday]
    if not slots:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{dentist['full_name']} no tiene horario configurado ese día",
        )

    start_time, end_time = starts_at.time(), ends_at.time()
    fits = any(
        _parse_time(slot["start_time"]) <= start_time and end_time <= _parse_time(slot["end_time"])
        for slot in slots
    )
    if not fits:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{dentist['full_name']} no atiende en ese horario",
        )


async def _assert_no_overlap(
    dentist_id: ObjectId,
    starts_at: datetime,
    duration_minutes: int,
    exclude_id: ObjectId | None = None,
) -> None:
    """Dos citas del mismo dentista se solapan si una empieza antes de que la otra termine.

    Las citas canceladas liberan el horario.
    """
    ends_at = starts_at + timedelta(minutes=duration_minutes)
    query: dict[str, Any] = {
        "dentist_id": dentist_id,
        "status": {"$ne": AppointmentStatus.cancelled.value},
        "starts_at": {"$lt": ends_at},
        # fin de la cita existente > inicio de la nueva; el fin se calcula al vuelo
        "$expr": {
            "$gt": [
                {"$add": ["$starts_at", {"$multiply": ["$duration_minutes", 60000]}]},
                starts_at,
            ]
        },
    }
    if exclude_id is not None:
        query["_id"] = {"$ne": exclude_id}

    clash = await get_db().appointments.find_one(query)
    if clash is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"{clash['dentist_name']} ya tiene una cita de {clash['starts_at']:%Y-%m-%d %H:%M} "
                f"por {clash['duration_minutes']} minutos"
            ),
        )


@router.post(
    "",
    response_model=AppointmentOut,
    status_code=status.HTTP_201_CREATED,
    summary="Agendar cita",
    description=(
        "Rechaza con 409 si el dentista ya tiene otra cita solapada, si está fuera de su horario "
        "configurado o si está inactivo."
    ),
)
async def create_appointment(payload: AppointmentCreate) -> Any:
    patient_oid = await _patient_or_404(payload.patient_id)
    dentist = await _dentist_or_404(payload.dentist_id)
    dentist_oid = dentist["_id"]
    ends_at = payload.starts_at + timedelta(minutes=payload.duration_minutes)

    _assert_within_schedule(dentist, payload.starts_at, ends_at)
    await _assert_no_overlap(dentist_oid, payload.starts_at, payload.duration_minutes)

    now = datetime.now(timezone.utc)
    doc = payload.model_dump()
    doc["patient_id"] = patient_oid
    doc["dentist_id"] = dentist_oid
    doc["dentist_name"] = dentist["full_name"]
    doc["status"] = AppointmentStatus.scheduled.value
    doc["created_at"] = now
    doc["updated_at"] = now

    result = await get_db().appointments.insert_one(doc)
    doc["_id"] = result.inserted_id
    return serialize(doc)


@router.get(
    "",
    response_model=list[AppointmentOut],
    summary="Listar citas",
    description="Filtros opcionales por paciente, dentista, estado y rango de fechas.",
)
async def list_appointments(
    patient_id: str | None = Query(default=None),
    dentist_id: str | None = Query(default=None),
    appointment_status: AppointmentStatus | None = Query(default=None, alias="status"),
    date_from: datetime | None = Query(default=None, description="Inicio del rango (inclusive)"),
    date_to: datetime | None = Query(default=None, description="Fin del rango (inclusive)"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> Any:
    query: dict[str, Any] = {}
    if patient_id:
        query["patient_id"] = await _patient_or_404(patient_id)
    if dentist_id:
        oid = to_object_id(dentist_id)
        if oid is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No existe un odontólogo con id '{dentist_id}'",
            )
        query["dentist_id"] = oid
    if appointment_status:
        query["status"] = appointment_status.value
    if date_from or date_to:
        span: dict[str, datetime] = {}
        if date_from:
            span["$gte"] = date_from
        if date_to:
            span["$lte"] = date_to
        query["starts_at"] = span

    cursor = get_db().appointments.find(query).sort("starts_at", 1).skip(skip).limit(limit)
    return [serialize(doc) async for doc in cursor]


@router.get("/{appointment_id}", response_model=AppointmentOut, summary="Obtener cita por id")
async def get_appointment(appointment_id: str) -> Any:
    return serialize(await _get_or_404(appointment_id))


@router.put(
    "/{appointment_id}",
    response_model=AppointmentOut,
    summary="Actualizar cita",
    description="Revalida el solapamiento y el horario si cambia el dentista, la fecha o la duración.",
)
async def update_appointment(appointment_id: str, payload: AppointmentUpdate) -> Any:
    current = await _get_or_404(appointment_id)

    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No se envió ningún campo para actualizar",
        )
    if "status" in changes:
        changes["status"] = changes["status"].value

    dentist = None
    if "dentist_id" in changes:
        dentist = await _dentist_or_404(changes["dentist_id"])
        changes["dentist_id"] = dentist["_id"]
        changes["dentist_name"] = dentist["full_name"]

    merged = {**current, **changes}
    if merged["status"] != AppointmentStatus.cancelled.value:
        if dentist is None:
            dentist = await get_db().dentists.find_one({"_id": merged["dentist_id"]})
        ends_at = merged["starts_at"] + timedelta(minutes=merged["duration_minutes"])
        _assert_within_schedule(dentist, merged["starts_at"], ends_at)
        await _assert_no_overlap(
            merged["dentist_id"],
            merged["starts_at"],
            merged["duration_minutes"],
            exclude_id=current["_id"],
        )

    changes["updated_at"] = datetime.now(timezone.utc)
    doc = await get_db().appointments.find_one_and_update(
        {"_id": current["_id"]},
        {"$set": changes},
        return_document=True,
    )
    return serialize(doc)


@router.patch(
    "/{appointment_id}/status",
    response_model=AppointmentOut,
    summary="Cambiar el estado de una cita",
)
async def update_status(appointment_id: str, payload: AppointmentStatusUpdate) -> Any:
    current = await _get_or_404(appointment_id)
    doc = await get_db().appointments.find_one_and_update(
        {"_id": current["_id"]},
        {"$set": {"status": payload.status.value, "updated_at": datetime.now(timezone.utc)}},
        return_document=True,
    )
    return serialize(doc)


@router.delete(
    "/{appointment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar cita",
)
async def delete_appointment(appointment_id: str) -> Response:
    current = await _get_or_404(appointment_id)
    await get_db().appointments.delete_one({"_id": current["_id"]})
    return Response(status_code=status.HTTP_204_NO_CONTENT)
