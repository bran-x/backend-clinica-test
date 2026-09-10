from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from ..database import get_db
from ..models import DentistCreate, DentistOut, DentistUpdate, serialize, to_object_id
from ..security import get_current_user

router = APIRouter(
    prefix="/dentists",
    tags=["Odontólogos"],
    dependencies=[Depends(get_current_user)],
)


async def _get_or_404(dentist_id: str) -> dict[str, Any]:
    oid = to_object_id(dentist_id)
    doc = await get_db().dentists.find_one({"_id": oid}) if oid else None
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Odontólogo no encontrado")
    return doc


@router.post(
    "",
    response_model=DentistOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar odontólogo",
)
async def create_dentist(payload: DentistCreate) -> Any:
    now = datetime.now(timezone.utc)
    doc = payload.model_dump(mode="json")
    doc["schedule_exceptions"] = []
    doc["is_active"] = True
    doc["created_at"] = now
    doc["updated_at"] = now

    result = await get_db().dentists.insert_one(doc)
    doc["_id"] = result.inserted_id
    return serialize(doc)


@router.get(
    "",
    response_model=list[DentistOut],
    summary="Listar odontólogos",
)
async def list_dentists(
    q: str | None = Query(default=None, description="Busca por nombre o especialidad"),
    is_active: bool | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> Any:
    query: dict[str, Any] = {}
    if q:
        query["$or"] = [
            {"full_name": {"$regex": q, "$options": "i"}},
            {"specialties": {"$regex": q, "$options": "i"}},
        ]
    if is_active is not None:
        query["is_active"] = is_active

    cursor = get_db().dentists.find(query).sort("full_name", 1).skip(skip).limit(limit)
    return [serialize(doc) async for doc in cursor]


@router.get("/{dentist_id}", response_model=DentistOut, summary="Obtener odontólogo por id")
async def get_dentist(dentist_id: str) -> Any:
    return serialize(await _get_or_404(dentist_id))


@router.put(
    "/{dentist_id}",
    response_model=DentistOut,
    summary="Actualizar odontólogo",
    description="Actualización parcial: solo se tocan los campos enviados.",
)
async def update_dentist(dentist_id: str, payload: DentistUpdate) -> Any:
    current = await _get_or_404(dentist_id)

    changes = payload.model_dump(mode="json", exclude_unset=True)
    if not changes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No se envió ningún campo para actualizar",
        )
    changes["updated_at"] = datetime.now(timezone.utc)

    doc = await get_db().dentists.find_one_and_update(
        {"_id": current["_id"]},
        {"$set": changes},
        return_document=True,
    )

    if "full_name" in changes:
        # Las citas ya agendadas guardan el nombre desnormalizado; se refresca al vuelo.
        await get_db().appointments.update_many(
            {"dentist_id": current["_id"]},
            {"$set": {"dentist_name": changes["full_name"]}},
        )

    return serialize(doc)


@router.delete(
    "/{dentist_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar odontólogo",
    description="Rechaza con 409 si el odontólogo tiene citas agendadas o en curso.",
)
async def delete_dentist(dentist_id: str) -> Response:
    current = await _get_or_404(dentist_id)

    has_active_appointments = await get_db().appointments.find_one(
        {"dentist_id": current["_id"], "status": {"$ne": "cancelled"}}
    )
    if has_active_appointments:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se puede eliminar: el odontólogo tiene citas agendadas",
        )

    await get_db().dentists.delete_one({"_id": current["_id"]})
    return Response(status_code=status.HTTP_204_NO_CONTENT)
