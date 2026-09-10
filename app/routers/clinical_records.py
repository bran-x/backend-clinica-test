from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from ..database import get_db
from ..models import ClinicalRecordCreate, ClinicalRecordOut, ClinicalRecordUpdate, serialize, to_object_id
from ..security import get_current_user

router = APIRouter(
    prefix="/clinical-records",
    tags=["Historia clínica"],
    dependencies=[Depends(get_current_user)],
)


async def _get_or_404(record_id: str) -> dict[str, Any]:
    oid = to_object_id(record_id)
    doc = await get_db().clinical_records.find_one({"_id": oid}) if oid else None
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Registro clínico no encontrado")
    return doc


async def _patient_or_404(patient_id: str):
    oid = to_object_id(patient_id)
    if oid is None or await get_db().patients.find_one({"_id": oid}) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe un paciente con id '{patient_id}'",
        )
    return oid


async def _dentist_or_404(dentist_id: str):
    oid = to_object_id(dentist_id)
    if oid is None or await get_db().dentists.find_one({"_id": oid}) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe un odontólogo con id '{dentist_id}'",
        )
    return oid


async def _appointment_or_404(appointment_id: str):
    oid = to_object_id(appointment_id)
    if oid is None or await get_db().appointments.find_one({"_id": oid}) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe una cita con id '{appointment_id}'",
        )
    return oid


@router.post(
    "",
    response_model=ClinicalRecordOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear registro de historia clínica",
    description="Incluye opcionalmente entradas de odontograma (pieza FDI, superficie, condición).",
)
async def create_clinical_record(payload: ClinicalRecordCreate) -> Any:
    patient_oid = await _patient_or_404(payload.patient_id)
    dentist_oid = await _dentist_or_404(payload.dentist_id)
    appointment_oid = (
        await _appointment_or_404(payload.appointment_id) if payload.appointment_id else None
    )

    doc = payload.model_dump()
    doc["patient_id"] = patient_oid
    doc["dentist_id"] = dentist_oid
    doc["appointment_id"] = appointment_oid
    doc["created_at"] = datetime.now(timezone.utc)

    result = await get_db().clinical_records.insert_one(doc)
    doc["_id"] = result.inserted_id
    return serialize(doc)


@router.get(
    "",
    response_model=list[ClinicalRecordOut],
    summary="Listar registros de historia clínica",
    description="Filtros opcionales por paciente y odontólogo.",
)
async def list_clinical_records(
    patient_id: str | None = Query(default=None),
    dentist_id: str | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> Any:
    query: dict[str, Any] = {}
    if patient_id:
        query["patient_id"] = await _patient_or_404(patient_id)
    if dentist_id:
        query["dentist_id"] = await _dentist_or_404(dentist_id)

    cursor = get_db().clinical_records.find(query).sort("created_at", -1).skip(skip).limit(limit)
    return [serialize(doc) async for doc in cursor]


@router.get("/{record_id}", response_model=ClinicalRecordOut, summary="Obtener registro por id")
async def get_clinical_record(record_id: str) -> Any:
    return serialize(await _get_or_404(record_id))


@router.put(
    "/{record_id}",
    response_model=ClinicalRecordOut,
    summary="Actualizar registro de historia clínica",
    description="Actualización parcial: solo se tocan los campos enviados. `odontogram_entries` reemplaza la lista completa.",
)
async def update_clinical_record(record_id: str, payload: ClinicalRecordUpdate) -> Any:
    current = await _get_or_404(record_id)

    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No se envió ningún campo para actualizar",
        )

    doc = await get_db().clinical_records.find_one_and_update(
        {"_id": current["_id"]},
        {"$set": changes},
        return_document=True,
    )
    return serialize(doc)


@router.delete(
    "/{record_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar registro de historia clínica",
)
async def delete_clinical_record(record_id: str) -> Response:
    current = await _get_or_404(record_id)
    await get_db().clinical_records.delete_one({"_id": current["_id"]})
    return Response(status_code=status.HTTP_204_NO_CONTENT)
