"""Helpers compartidos por los routers para evitar duplicación.

Centraliza patrones repetidos: resolver un ObjectId o devolver 404, verificar
que un documento referenciado exista, y construir el getter `_get_or_404` de
una colección con un mensaje de error propio.
"""

from typing import Any, Awaitable, Callable

from fastapi import HTTPException, status
from motor.motor_asyncio import AsyncIOMotorCollection

from .models import to_object_id


async def get_or_404(
    collection: AsyncIOMotorCollection,
    doc_id: str,
    *,
    not_found_detail: str,
) -> dict[str, Any]:
    """Busca un documento por id (string) en `collection`; 404 si no es un ObjectId válido o no existe."""
    oid = to_object_id(doc_id)
    doc = await collection.find_one({"_id": oid}) if oid else None
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=not_found_detail)
    return doc


def make_get_or_404(
    collection_getter: Callable[[], AsyncIOMotorCollection],
    not_found_detail: str,
) -> Callable[[str], Awaitable[dict[str, Any]]]:
    """Crea una función `_get_or_404(id)` ligada a una colección y mensaje de error fijos.

    Se evalúa `collection_getter()` en cada llamada (no al definir la función) para
    respetar el patrón de la app de resolver `get_db()` de forma perezosa.
    """

    async def _get_or_404(doc_id: str) -> dict[str, Any]:
        return await get_or_404(collection_getter(), doc_id, not_found_detail=not_found_detail)

    return _get_or_404


async def require_reference(
    collection: AsyncIOMotorCollection,
    ref_id: str,
    *,
    not_found_detail: str,
):
    """Verifica que `ref_id` sea un ObjectId válido y exista en `collection`; devuelve el ObjectId.

    Usado para validar referencias entre entidades (paciente/dentista/tratamiento/cita)
    sin necesitar el documento completo.
    """
    oid = to_object_id(ref_id)
    if oid is None or await collection.find_one({"_id": oid}) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=not_found_detail)
    return oid


def require_no_pending_update(changes: dict[str, Any]) -> None:
    """Lanza 400 si un PUT/PATCH de actualización parcial no trae ningún campo."""
    if not changes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No se envió ningún campo para actualizar",
        )
