from datetime import date, datetime
from enum import Enum
from typing import Annotated, Any

from bson import ObjectId
from pydantic import BaseModel, BeforeValidator, EmailStr, Field

# ObjectId de Mongo expuesto como string en la API y en el schema de Swagger.
PyObjectId = Annotated[str, BeforeValidator(str)]


def to_object_id(value: str) -> ObjectId | None:
    """Devuelve None si el string no es un ObjectId válido (para responder 404 sin reventar)."""
    return ObjectId(value) if ObjectId.is_valid(value) else None


class Role(str, Enum):
    admin = "admin"
    dentist = "dentist"
    staff = "staff"


class AppointmentStatus(str, Enum):
    scheduled = "scheduled"
    completed = "completed"
    cancelled = "cancelled"


# ---------- Auth / usuarios ----------


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=50, examples=["admin"])
    password: str = Field(min_length=6, max_length=128, examples=["admin123"])
    full_name: str = Field(min_length=1, max_length=120, examples=["Ana Torres"])
    role: Role = Role.staff


class UserOut(BaseModel):
    id: PyObjectId
    username: str
    full_name: str
    role: Role
    created_at: datetime


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


# ---------- Pacientes ----------


class PatientBase(BaseModel):
    first_name: str = Field(min_length=1, max_length=80, examples=["Lucía"])
    last_name: str = Field(min_length=1, max_length=80, examples=["Ramírez"])
    document_id: str = Field(min_length=3, max_length=30, examples=["70123456"])
    email: EmailStr | None = Field(default=None, examples=["lucia@example.com"])
    phone: str | None = Field(default=None, max_length=30, examples=["+51 987654321"])
    birth_date: date | None = Field(default=None, examples=["1990-05-14"])
    notes: str | None = Field(default=None, max_length=1000)


class PatientCreate(PatientBase):
    pass


class PatientUpdate(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=80)
    last_name: str | None = Field(default=None, min_length=1, max_length=80)
    document_id: str | None = Field(default=None, min_length=3, max_length=30)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30)
    birth_date: date | None = None
    notes: str | None = Field(default=None, max_length=1000)


class PatientOut(PatientBase):
    id: PyObjectId
    created_at: datetime
    updated_at: datetime


# ---------- Citas ----------


class AppointmentBase(BaseModel):
    patient_id: str = Field(examples=["665f1a2b3c4d5e6f7a8b9c0d"])
    dentist_name: str = Field(min_length=1, max_length=120, examples=["Dr. Pérez"])
    starts_at: datetime = Field(examples=["2026-08-01T10:00:00"])
    duration_minutes: int = Field(default=30, ge=5, le=480)
    reason: str = Field(min_length=1, max_length=300, examples=["Limpieza dental"])


class AppointmentCreate(AppointmentBase):
    pass


class AppointmentUpdate(BaseModel):
    dentist_name: str | None = Field(default=None, min_length=1, max_length=120)
    starts_at: datetime | None = None
    duration_minutes: int | None = Field(default=None, ge=5, le=480)
    reason: str | None = Field(default=None, min_length=1, max_length=300)
    status: AppointmentStatus | None = None


class AppointmentStatusUpdate(BaseModel):
    status: AppointmentStatus


class AppointmentOut(AppointmentBase):
    id: PyObjectId
    patient_id: PyObjectId
    status: AppointmentStatus
    created_at: datetime
    updated_at: datetime


def serialize(doc: dict[str, Any]) -> dict[str, Any]:
    """Prepara un documento de Mongo para la API: `_id` pasa a `id` y los ObjectId a str."""
    out = dict(doc)
    if "_id" in out:
        out["id"] = out.pop("_id")
    for key, value in out.items():
        if isinstance(value, ObjectId):
            out[key] = str(value)
    return out
