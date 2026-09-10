from datetime import date, datetime, time, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pymongo.errors import DuplicateKeyError

from ..database import get_db
from ..models import PatientCreate, PatientOut, PatientUpdate, serialize, to_object_id
from ..security import get_current_user

router = APIRouter(
    prefix="/patients",
    tags=["Pacientes"],
    dependencies=[Depends(get_current_user)],
)


def _encode_dates(data: dict[str, Any]) -> dict[str, Any]:
    """Mongo no almacena `date`, solo `datetime`. Se guarda a medianoche UTC."""
    if isinstance(data.get("birth_date"), date):
        data["birth_date"] = datetime.combine(data["birth_date"], time.min)
    return data


async def _get_or_404(patient_id: str) -> dict[str, Any]:
    oid = to_object_id(patient_id)
    doc = await get_db().patients.find_one({"_id": oid}) if oid else None
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Paciente no encontrado")
    return doc


@router.post(
    "",
    response_model=PatientOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear paciente",
)
async def create_patient(payload: PatientCreate) -> Any:
    now = datetime.now(timezone.utc)
    doc = _encode_dates(payload.model_dump())
    doc["created_at"] = now
    doc["updated_at"] = now

    try:
        result = await get_db().patients.insert_one(doc)
    except DuplicateKeyError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya existe un paciente con documento '{payload.document_id}'",
        )
    doc["_id"] = result.inserted_id
    return serialize(doc)


@router.get(
    "",
    response_model=list[PatientOut],
    summary="Listar pacientes",
    description="Paginado. `q` busca por nombre, apellido o documento (sin distinguir mayúsculas).",
)
async def list_patients(
    q: str | None = Query(default=None, description="Texto a buscar"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> Any:
    query: dict[str, Any] = {}
    if q:
        query["$or"] = [
            {"first_name": {"$regex": q, "$options": "i"}},
            {"last_name": {"$regex": q, "$options": "i"}},
            {"document_id": {"$regex": q, "$options": "i"}},
        ]

    cursor = get_db().patients.find(query).sort("last_name", 1).skip(skip).limit(limit)
    return [serialize(doc) async for doc in cursor]


@router.get("/{patient_id}", response_model=PatientOut, summary="Obtener paciente por id")
async def get_patient(patient_id: str) -> Any:
    return serialize(await _get_or_404(patient_id))


@router.put(
    "/{patient_id}",
    response_model=PatientOut,
    summary="Actualizar paciente",
    description="Actualización parcial: solo se tocan los campos enviados.",
)
async def update_patient(patient_id: str, payload: PatientUpdate) -> Any:
    await _get_or_404(patient_id)

    changes = _encode_dates(payload.model_dump(exclude_unset=True))
    if not changes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No se envió ningún campo para actualizar",
        )
    changes["updated_at"] = datetime.now(timezone.utc)

    try:
        doc = await get_db().patients.find_one_and_update(
            {"_id": to_object_id(patient_id)},
            {"$set": changes},
            return_document=True,
        )
    except DuplicateKeyError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya existe un paciente con documento '{changes.get('document_id')}'",
        )
    return serialize(doc)


@router.delete(
    "/{patient_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar paciente",
    description="Borra también sus citas, historia clínica y planes de tratamiento (cascada).",
)
async def delete_patient(patient_id: str) -> Response:
    await _get_or_404(patient_id)
    oid = to_object_id(patient_id)

    db = get_db()
    await db.appointments.delete_many({"patient_id": oid})
    await db.clinical_records.delete_many({"patient_id": oid})
    await db.treatment_plans.delete_many({"patient_id": oid})
    await db.patients.delete_one({"_id": oid})
    return Response(status_code=status.HTTP_204_NO_CONTENT)
