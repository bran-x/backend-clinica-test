"""Carga datos de ejemplo. Idempotente: limpia las colecciones antes de insertar.

Uso:  .venv\\Scripts\\python seed.py
"""

import asyncio
from datetime import datetime, timedelta, timezone

from app.database import close_client, create_indexes, get_db
from app.models import AppointmentStatus, Role, TreatmentPlanStatus
from app.security import hash_password

PATIENTS = [
    ("Lucía", "Ramírez", "70123456", "lucia@example.com", "+51 987654321", datetime(1990, 5, 14)),
    ("Carlos", "Mendoza", "40987654", "carlos@example.com", "+51 912345678", datetime(1985, 11, 2)),
    ("Ana", "Quispe", "45678912", "ana@example.com", "+51 999888777", datetime(1998, 3, 21)),
    ("Jorge", "Salazar", "12345678", "jorge@example.com", "+51 955443322", datetime(1975, 7, 8)),
    ("María", "Fernández", "76543210", "maria@example.com", "+51 933221100", datetime(2001, 1, 30)),
]

# weekday: 0=domingo .. 6=sábado. Horario de lunes(1) a viernes(5), 09:00-17:00.
WEEKDAY_SCHEDULE = [
    {"weekday": day, "start_time": "09:00:00", "end_time": "17:00:00"} for day in range(1, 6)
]

DENTISTS = [
    {
        "full_name": "Dr. Pérez",
        "license_number": "COP-10234",
        "specialties": ["Odontología general", "Endodoncia"],
        "color_hex": "#006c9a",
        "bio": "Especialista en endodoncia con 10 años de experiencia.",
        "work_schedule": WEEKDAY_SCHEDULE,
    },
    {
        "full_name": "Dra. Gómez",
        "license_number": "COP-10987",
        "specialties": ["Ortodoncia", "Odontopediatría"],
        "color_hex": "#8a3ffc",
        "bio": "Ortodoncista, atiende adultos y niños.",
        "work_schedule": WEEKDAY_SCHEDULE,
    },
]

REASONS = [
    "Limpieza dental",
    "Control de ortodoncia",
    "Extracción de muela del juicio",
    "Empaste",
    "Blanqueamiento",
    "Evaluación inicial",
    "Endodoncia",
    "Revisión post-operatoria",
]

TREATMENTS = [
    {
        "category": "Preventivo",
        "code": "D1110",
        "name": "Limpieza dental",
        "description": "Profilaxis dental estándar",
        "default_price": 80.0,
        "default_duration_minutes": 30,
    },
    {
        "category": "Restaurativo",
        "code": "D2140",
        "name": "Resina compuesta (1 superficie)",
        "description": "Restauración con resina en pieza posterior o anterior",
        "default_price": 120.0,
        "default_duration_minutes": 45,
    },
    {
        "category": "Endodoncia",
        "code": "D3310",
        "name": "Endodoncia unirradicular",
        "description": "Tratamiento de conducto en pieza de una raíz",
        "default_price": 350.0,
        "default_duration_minutes": 90,
    },
    {
        "category": "Cirugía",
        "code": "D7140",
        "name": "Extracción simple",
        "description": "Extracción de pieza dental erupcionada",
        "default_price": 150.0,
        "default_duration_minutes": 30,
    },
    {
        "category": "Estética",
        "code": "D9972",
        "name": "Blanqueamiento dental",
        "description": "Blanqueamiento en consultorio",
        "default_price": 280.0,
        "default_duration_minutes": 60,
    },
]


async def main() -> None:
    db = get_db()
    await create_indexes()

    await db.users.delete_many({})
    await db.patients.delete_many({})
    await db.dentists.delete_many({})
    await db.appointments.delete_many({})
    await db.clinical_records.delete_many({})
    await db.treatments.delete_many({})
    await db.treatment_plans.delete_many({})

    now = datetime.now(timezone.utc)

    await db.users.insert_many(
        [
            {
                "username": "admin",
                "hashed_password": hash_password("admin123"),
                "full_name": "Administrador Demo",
                "role": Role.admin.value,
                "created_at": now,
            },
            {
                "username": "recepcion",
                "hashed_password": hash_password("recepcion123"),
                "full_name": "Recepción Demo",
                "role": Role.staff.value,
                "created_at": now,
            },
        ]
    )
    print("usuarios insertados: 2 (admin/admin123, recepcion/recepcion123)")

    patient_docs = [
        {
            "first_name": first,
            "last_name": last,
            "document_id": doc_id,
            "email": email,
            "phone": phone,
            "birth_date": birth,
            "notes": None,
            "created_at": now,
            "updated_at": now,
        }
        for first, last, doc_id, email, phone, birth in PATIENTS
    ]
    patient_ids = (await db.patients.insert_many(patient_docs)).inserted_ids
    print(f"pacientes insertados: {len(patient_ids)}")

    dentist_docs = [
        {
            **dentist,
            "schedule_exceptions": [],
            "is_active": True,
            "created_at": now,
            "updated_at": now,
        }
        for dentist in DENTISTS
    ]
    dentist_ids = (await db.dentists.insert_many(dentist_docs)).inserted_ids
    print(f"odontólogos insertados: {len(dentist_ids)}")

    treatment_docs = [{**treatment, "is_active": True, "created_at": now} for treatment in TREATMENTS]
    treatment_ids = (await db.treatments.insert_many(treatment_docs)).inserted_ids
    print(f"tratamientos insertados: {len(treatment_ids)}")

    # Citas repartidas en los próximos días laborales (09:00-17:00), sin solaparse por dentista.
    base = (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    while (base.weekday() + 1) % 7 == 0:  # evita domingo
        base += timedelta(days=1)

    appointments = []
    for i, reason in enumerate(REASONS):
        dentist_index = i % 2
        starts_at = base + timedelta(days=i // 2, hours=(i % 4))
        appointments.append(
            {
                "patient_id": patient_ids[i % len(patient_ids)],
                "dentist_id": dentist_ids[dentist_index],
                "dentist_name": DENTISTS[dentist_index]["full_name"],
                "starts_at": starts_at,
                "duration_minutes": 30 if i % 3 else 60,
                "reason": reason,
                "status": AppointmentStatus.scheduled.value,
                "created_at": now,
                "updated_at": now,
            }
        )
    appointment_ids = (await db.appointments.insert_many(appointments)).inserted_ids
    print(f"citas insertadas: {len(appointment_ids)}")

    # Historia clínica de ejemplo con odontograma para la primera paciente.
    clinical_record = {
        "patient_id": patient_ids[0],
        "dentist_id": dentist_ids[0],
        "appointment_id": None,
        "chief_complaint": "Sensibilidad al frío en molar inferior",
        "diagnosis": "Caries oclusal en pieza 36",
        "notes": "Se indica resina compuesta y control en 2 semanas.",
        "odontogram_entries": [
            {
                "tooth_fdi": "36",
                "surface": "oclusal",
                "condition": "caries",
                "notes": "Caries media, sin compromiso pulpar",
            },
            {
                "tooth_fdi": "16",
                "surface": None,
                "condition": "restauracion",
                "notes": "Resina en buen estado",
            },
        ],
        "created_at": now,
    }
    await db.clinical_records.insert_one(clinical_record)
    print("registros clínicos insertados: 1")

    # Plan de tratamiento de ejemplo asociado al diagnóstico anterior.
    treatment_plan = {
        "patient_id": patient_ids[0],
        "dentist_id": dentist_ids[0],
        "title": "Tratamiento de caries pieza 36",
        "status": TreatmentPlanStatus.accepted.value,
        "items": [
            {
                "treatment_id": treatment_ids[1],
                "tooth_fdi": "36",
                "quantity": 1,
                "unit_price": TREATMENTS[1]["default_price"],
                "status": "pending",
            }
        ],
        "total_estimated": TREATMENTS[1]["default_price"],
        "created_at": now,
    }
    await db.treatment_plans.insert_one(treatment_plan)
    print("planes de tratamiento insertados: 1")

    await close_client()


if __name__ == "__main__":
    asyncio.run(main())
