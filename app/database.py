from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from .config import settings

client: AsyncIOMotorClient | None = None


def get_client() -> AsyncIOMotorClient:
    global client
    if client is None:
        client = AsyncIOMotorClient(settings.mongo_uri)
    return client


def get_db() -> AsyncIOMotorDatabase:
    return get_client()[settings.mongo_db]


async def close_client() -> None:
    global client
    if client is not None:
        client.close()
        client = None


async def create_indexes() -> None:
    db = get_db()
    await db.users.create_index("username", unique=True)
    await db.patients.create_index("document_id", unique=True)
    await db.patients.create_index([("last_name", 1), ("first_name", 1)])
    await db.appointments.create_index([("dentist_name", 1), ("starts_at", 1)])
    await db.appointments.create_index("patient_id")
