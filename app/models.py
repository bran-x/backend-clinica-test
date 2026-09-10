from datetime import date as date_
from datetime import datetime, time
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


class TreatmentPlanStatus(str, Enum):
    proposed = "proposed"
    accepted = "accepted"
    in_progress = "in_progress"
    completed = "completed"
    cancelled = "cancelled"


class TreatmentPlanItemStatus(str, Enum):
    pending = "pending"
    done = "done"
    skipped = "skipped"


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
    birth_date: date_ | None = Field(default=None, examples=["1990-05-14"])
    notes: str | None = Field(default=None, max_length=1000)


class PatientCreate(PatientBase):
    pass


class PatientUpdate(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=80)
    last_name: str | None = Field(default=None, min_length=1, max_length=80)
    document_id: str | None = Field(default=None, min_length=3, max_length=30)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30)
    birth_date: date_ | None = None
    notes: str | None = Field(default=None, max_length=1000)


class PatientOut(PatientBase):
    id: PyObjectId
    created_at: datetime
    updated_at: datetime


# ---------- Odontólogos ----------


class DentistScheduleSlot(BaseModel):
    """Bloque recurrente semanal de disponibilidad."""

    weekday: int = Field(ge=0, le=6, description="0=domingo .. 6=sábado", examples=[1])
    start_time: time = Field(examples=["09:00:00"])
    end_time: time = Field(examples=["17:00:00"])


class DentistScheduleException(BaseModel):
    """Excepción puntual (licencia, feriado, disponibilidad extra) para una fecha."""

    date: date_ = Field(examples=["2026-12-25"])
    is_available: bool = Field(default=False, description="true si abre horario extra ese día")
    reason: str | None = Field(default=None, max_length=200)


class DentistBase(BaseModel):
    full_name: str = Field(min_length=1, max_length=120, examples=["Dra. Gómez"])
    license_number: str | None = Field(default=None, max_length=40, examples=["COP-12345"])
    specialties: list[str] = Field(default_factory=list, examples=[["Ortodoncia"]])
    color_hex: str | None = Field(default=None, max_length=7, examples=["#006c9a"])
    bio: str | None = Field(default=None, max_length=500)
    work_schedule: list[DentistScheduleSlot] = Field(default_factory=list)


class DentistCreate(DentistBase):
    pass


class DentistUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    license_number: str | None = Field(default=None, max_length=40)
    specialties: list[str] | None = None
    color_hex: str | None = Field(default=None, max_length=7)
    bio: str | None = Field(default=None, max_length=500)
    work_schedule: list[DentistScheduleSlot] | None = None
    schedule_exceptions: list[DentistScheduleException] | None = None
    is_active: bool | None = None


class DentistOut(DentistBase):
    id: PyObjectId
    schedule_exceptions: list[DentistScheduleException] = Field(default_factory=list)
    is_active: bool
    created_at: datetime
    updated_at: datetime


# ---------- Citas ----------


class AppointmentBase(BaseModel):
    patient_id: str = Field(examples=["665f1a2b3c4d5e6f7a8b9c0d"])
    dentist_id: str = Field(examples=["665f1a2b3c4d5e6f7a8b9c0e"])
    starts_at: datetime = Field(examples=["2026-08-01T10:00:00"])
    duration_minutes: int = Field(default=30, ge=5, le=480)
    reason: str = Field(min_length=1, max_length=300, examples=["Limpieza dental"])


class AppointmentCreate(AppointmentBase):
    pass


class AppointmentUpdate(BaseModel):
    dentist_id: str | None = Field(default=None)
    starts_at: datetime | None = None
    duration_minutes: int | None = Field(default=None, ge=5, le=480)
    reason: str | None = Field(default=None, min_length=1, max_length=300)
    status: AppointmentStatus | None = None


class AppointmentStatusUpdate(BaseModel):
    status: AppointmentStatus


class AppointmentOut(AppointmentBase):
    id: PyObjectId
    patient_id: PyObjectId
    dentist_id: PyObjectId
    dentist_name: str = Field(description="Nombre del dentista al momento de agendar (desnormalizado)")
    status: AppointmentStatus
    created_at: datetime
    updated_at: datetime


# ---------- Historia clínica / odontograma ----------


class OdontogramEntry(BaseModel):
    tooth_fdi: str = Field(min_length=2, max_length=2, examples=["11"], description="Notación FDI, 11-48")
    surface: str | None = Field(
        default=None, max_length=20, examples=["oclusal"], description="mesial|distal|oclusal|vestibular|lingual"
    )
    condition: str = Field(min_length=1, max_length=40, examples=["caries"])
    notes: str | None = Field(default=None, max_length=300)


class ClinicalRecordBase(BaseModel):
    patient_id: str = Field(examples=["665f1a2b3c4d5e6f7a8b9c0d"])
    dentist_id: str = Field(examples=["665f1a2b3c4d5e6f7a8b9c0e"])
    appointment_id: str | None = Field(default=None, description="Cita asociada, si aplica")
    chief_complaint: str | None = Field(default=None, max_length=300)
    diagnosis: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=1000)
    odontogram_entries: list[OdontogramEntry] = Field(default_factory=list)


class ClinicalRecordCreate(ClinicalRecordBase):
    pass


class ClinicalRecordUpdate(BaseModel):
    chief_complaint: str | None = Field(default=None, max_length=300)
    diagnosis: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=1000)
    odontogram_entries: list[OdontogramEntry] | None = None


class ClinicalRecordOut(ClinicalRecordBase):
    id: PyObjectId
    patient_id: PyObjectId
    dentist_id: PyObjectId
    appointment_id: PyObjectId | None = None
    created_at: datetime


# ---------- Catálogo de tratamientos ----------


class TreatmentBase(BaseModel):
    category: str = Field(min_length=1, max_length=60, examples=["Preventivo"])
    code: str | None = Field(default=None, max_length=30, examples=["D1110"])
    name: str = Field(min_length=1, max_length=120, examples=["Limpieza dental"])
    description: str | None = Field(default=None, max_length=500)
    default_price: float = Field(ge=0, examples=[80.0])
    default_duration_minutes: int = Field(default=30, ge=5, le=480)


class TreatmentCreate(TreatmentBase):
    pass


class TreatmentUpdate(BaseModel):
    category: str | None = Field(default=None, min_length=1, max_length=60)
    code: str | None = Field(default=None, max_length=30)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    default_price: float | None = Field(default=None, ge=0)
    default_duration_minutes: int | None = Field(default=None, ge=5, le=480)
    is_active: bool | None = None


class TreatmentOut(TreatmentBase):
    id: PyObjectId
    is_active: bool
    created_at: datetime


# ---------- Planes de tratamiento ----------


class TreatmentPlanItem(BaseModel):
    treatment_id: str = Field(examples=["665f1a2b3c4d5e6f7a8b9c0f"])
    tooth_fdi: str | None = Field(default=None, min_length=2, max_length=2, examples=["36"])
    quantity: int = Field(default=1, ge=1, le=32)
    unit_price: float = Field(ge=0)
    status: TreatmentPlanItemStatus = TreatmentPlanItemStatus.pending


class TreatmentPlanBase(BaseModel):
    patient_id: str = Field(examples=["665f1a2b3c4d5e6f7a8b9c0d"])
    dentist_id: str = Field(examples=["665f1a2b3c4d5e6f7a8b9c0e"])
    title: str = Field(min_length=1, max_length=150, examples=["Plan de rehabilitación oral"])
    items: list[TreatmentPlanItem] = Field(default_factory=list)


class TreatmentPlanCreate(TreatmentPlanBase):
    pass


class TreatmentPlanUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=150)
    status: TreatmentPlanStatus | None = None
    items: list[TreatmentPlanItem] | None = None


class TreatmentPlanOut(TreatmentPlanBase):
    id: PyObjectId
    patient_id: PyObjectId
    dentist_id: PyObjectId
    status: TreatmentPlanStatus
    total_estimated: float
    created_at: datetime


def serialize(doc: dict[str, Any]) -> dict[str, Any]:
    """Prepara un documento de Mongo para la API: `_id` pasa a `id` y los ObjectId a str."""
    out = dict(doc)
    if "_id" in out:
        out["id"] = out.pop("_id")
    for key, value in out.items():
        if isinstance(value, ObjectId):
            out[key] = str(value)
    return out
