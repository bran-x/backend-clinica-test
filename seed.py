"""Carga datos de ejemplo. Idempotente: limpia las colecciones antes de insertar.

Uso:  .venv\\Scripts\\python seed.py
"""

import asyncio
from datetime import datetime, timedelta, timezone

from app.database import close_client, create_indexes, get_db
from app.models import AppointmentStatus, Role
from app.security import hash_password

PATIENTS = [
    ("Lucía", "Ramírez", "70123456", "lucia@example.com", "+51 987654321", datetime(1990, 5, 14)),
    ("Carlos", "Mendoza", "40987654", "carlos@example.com", "+51 912345678", datetime(1985, 11, 2)),
    ("Ana", "Quispe", "45678912", "ana@example.com", "+51 999888777", datetime(1998, 3, 21)),
    ("Jorge", "Salazar", "12345678", "jorge@example.com", "+51 955443322", datetime(1975, 7, 8)),
    ("María", "Fernández", "76543210", "maria@example.com", "+51 933221100", datetime(2001, 1, 30)),
]

DENTISTS = ["Dr. Pérez", "Dra. Gómez"]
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


async def main() -> None:
    db = get_db()
    await create_indexes()

    await db.users.delete_many({})
    await db.patients.delete_many({})
    await db.appointments.delete_many({})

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

    # Citas repartidas en los próximos días, sin solaparse por dentista.
    base = (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    appointments = []
    for i, reason in enumerate(REASONS):
        dentist = DENTISTS[i % 2]
        starts_at = base + timedelta(days=i // 2, hours=(i % 4))
        appointments.append(
            {
                "patient_id": patient_ids[i % len(patient_ids)],
                "dentist_name": dentist,
                "starts_at": starts_at,
                "duration_minutes": 30 if i % 3 else 60,
                "reason": reason,
                "status": AppointmentStatus.scheduled.value,
                "created_at": now,
                "updated_at": now,
            }
        )
    await db.appointments.insert_many(appointments)
    print(f"citas insertadas: {len(appointments)}")

    await close_client()


if __name__ == "__main__":
    asyncio.run(main())
