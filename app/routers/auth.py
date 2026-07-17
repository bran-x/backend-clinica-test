from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm

from ..database import get_db
from ..models import Token, UserCreate, UserOut, serialize
from ..security import create_access_token, get_current_user, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["Autenticación"])


@router.post(
    "/register",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar un usuario",
    description="Abierto para facilitar la demo. En producción debería exigir rol admin.",
)
async def register(payload: UserCreate) -> Any:
    db = get_db()
    if await db.users.find_one({"username": payload.username}):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"El usuario '{payload.username}' ya existe",
        )

    doc = {
        "username": payload.username,
        "hashed_password": hash_password(payload.password),
        "full_name": payload.full_name,
        "role": payload.role.value,
        "created_at": datetime.now(timezone.utc),
    }
    result = await db.users.insert_one(doc)
    doc["_id"] = result.inserted_id
    return serialize(doc)


@router.post(
    "/login",
    response_model=Token,
    summary="Iniciar sesión y obtener un token JWT",
    description="Enviar usuario y contraseña como formulario. Copiar el `access_token` en el botón *Authorize*.",
)
async def login(form: OAuth2PasswordRequestForm = Depends()) -> Any:
    user = await get_db().users.find_one({"username": form.username})
    if user is None or not verify_password(form.password, user["hashed_password"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario o contraseña incorrectos",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return Token(access_token=create_access_token(str(user["_id"])))


@router.get("/me", response_model=UserOut, summary="Datos del usuario autenticado")
async def me(current_user: dict = Depends(get_current_user)) -> Any:
    return serialize(current_user)
