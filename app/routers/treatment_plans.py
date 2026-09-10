from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from ..database import get_db
from ..models import (
    TreatmentPlanCreate,
    TreatmentPlanItem,
    TreatmentPlanOut,
    TreatmentPlanStatus,
    TreatmentPlanUpdate,
    serialize,
    to_object_id,
)
from ..security import get_current_user

router = APIRouter(
    prefix="/treatment-plans",
    tags=["Planes de tratamiento"],
    dependencies=[Depends(get_current_user)],
)


async def _get_or_404(plan_id: str) -> dict[str, Any]:
    oid = to_object_id(plan_id)
    doc = await get_db().treatment_plans.find_one({"_id": oid}) if oid else None
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan de tratamiento no encontrado")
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


async def _validate_items(items: list[TreatmentPlanItem]) -> None:
    for item in items:
        oid = to_object_id(item.treatment_id)
        if oid is None or await get_db().treatments.find_one({"_id": oid}) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No existe un tratamiento con id '{item.treatment_id}'",
            )


def _total(items: list[dict[str, Any]]) -> float:
    return round(sum(item["quantity"] * item["unit_price"] for item in items), 2)


@router.post(
    "",
    response_model=TreatmentPlanOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear plan de tratamiento",
)
async def create_treatment_plan(payload: TreatmentPlanCreate) -> Any:
    patient_oid = await _patient_or_404(payload.patient_id)
    dentist_oid = await _dentist_or_404(payload.dentist_id)
    await _validate_items(payload.items)

    now = datetime.now(timezone.utc)
    doc = payload.model_dump()
    doc["patient_id"] = patient_oid
    doc["dentist_id"] = dentist_oid
    doc["status"] = TreatmentPlanStatus.proposed.value
    doc["total_estimated"] = _total(doc["items"])
    doc["created_at"] = now

    result = await get_db().treatment_plans.insert_one(doc)
    doc["_id"] = result.inserted_id
    return serialize(doc)


@router.get(
    "",
    response_model=list[TreatmentPlanOut],
    summary="Listar planes de tratamiento",
    description="Filtros opcionales por paciente, odontólogo y estado.",
)
async def list_treatment_plans(
    patient_id: str | None = Query(default=None),
    dentist_id: str | None = Query(default=None),
    plan_status: TreatmentPlanStatus | None = Query(default=None, alias="status"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> Any:
    query: dict[str, Any] = {}
    if patient_id:
        query["patient_id"] = await _patient_or_404(patient_id)
    if dentist_id:
        query["dentist_id"] = await _dentist_or_404(dentist_id)
    if plan_status:
        query["status"] = plan_status.value

    cursor = get_db().treatment_plans.find(query).sort("created_at", -1).skip(skip).limit(limit)
    return [serialize(doc) async for doc in cursor]


@router.get("/{plan_id}", response_model=TreatmentPlanOut, summary="Obtener plan por id")
async def get_treatment_plan(plan_id: str) -> Any:
    return serialize(await _get_or_404(plan_id))


@router.put(
    "/{plan_id}",
    response_model=TreatmentPlanOut,
    summary="Actualizar plan de tratamiento",
    description="Actualización parcial. `items` reemplaza la lista completa y recalcula el total estimado.",
)
async def update_treatment_plan(plan_id: str, payload: TreatmentPlanUpdate) -> Any:
    current = await _get_or_404(plan_id)

    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No se envió ningún campo para actualizar",
        )
    if "status" in changes:
        changes["status"] = changes["status"].value
    if "items" in changes:
        await _validate_items(payload.items or [])
        changes["total_estimated"] = _total(changes["items"])

    doc = await get_db().treatment_plans.find_one_and_update(
        {"_id": current["_id"]},
        {"$set": changes},
        return_document=True,
    )
    return serialize(doc)


@router.delete(
    "/{plan_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar plan de tratamiento",
)
async def delete_treatment_plan(plan_id: str) -> Response:
    current = await _get_or_404(plan_id)
    await get_db().treatment_plans.delete_one({"_id": current["_id"]})
    return Response(status_code=status.HTTP_204_NO_CONTENT)
