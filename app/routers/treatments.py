from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from ..database import get_db
from ..models import TreatmentCreate, TreatmentOut, TreatmentUpdate, serialize, to_object_id
from ..security import get_current_user

router = APIRouter(
    prefix="/treatments",
    tags=["Tratamientos"],
    dependencies=[Depends(get_current_user)],
)


async def _get_or_404(treatment_id: str) -> dict[str, Any]:
    oid = to_object_id(treatment_id)
    doc = await get_db().treatments.find_one({"_id": oid}) if oid else None
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tratamiento no encontrado")
    return doc


@router.post(
    "",
    response_model=TreatmentOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear tratamiento en el catálogo",
)
async def create_treatment(payload: TreatmentCreate) -> Any:
    now = datetime.now(timezone.utc)
    doc = payload.model_dump()
    doc["is_active"] = True
    doc["created_at"] = now

    result = await get_db().treatments.insert_one(doc)
    doc["_id"] = result.inserted_id
    return serialize(doc)


@router.get(
    "",
    response_model=list[TreatmentOut],
    summary="Listar tratamientos del catálogo",
)
async def list_treatments(
    q: str | None = Query(default=None, description="Busca por nombre o código"),
    category: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> Any:
    query: dict[str, Any] = {}
    if q:
        query["$or"] = [
            {"name": {"$regex": q, "$options": "i"}},
            {"code": {"$regex": q, "$options": "i"}},
        ]
    if category:
        query["category"] = category
    if is_active is not None:
        query["is_active"] = is_active

    cursor = get_db().treatments.find(query).sort("name", 1).skip(skip).limit(limit)
    return [serialize(doc) async for doc in cursor]


@router.get("/{treatment_id}", response_model=TreatmentOut, summary="Obtener tratamiento por id")
async def get_treatment(treatment_id: str) -> Any:
    return serialize(await _get_or_404(treatment_id))


@router.put(
    "/{treatment_id}",
    response_model=TreatmentOut,
    summary="Actualizar tratamiento",
    description="Actualización parcial: solo se tocan los campos enviados.",
)
async def update_treatment(treatment_id: str, payload: TreatmentUpdate) -> Any:
    current = await _get_or_404(treatment_id)

    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No se envió ningún campo para actualizar",
        )

    doc = await get_db().treatments.find_one_and_update(
        {"_id": current["_id"]},
        {"$set": changes},
        return_document=True,
    )
    return serialize(doc)


@router.delete(
    "/{treatment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar tratamiento del catálogo",
)
async def delete_treatment(treatment_id: str) -> Response:
    current = await _get_or_404(treatment_id)
    await get_db().treatments.delete_one({"_id": current["_id"]})
    return Response(status_code=status.HTTP_204_NO_CONTENT)
