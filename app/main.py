from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .database import close_client, create_indexes, get_client
from .routers import appointments, auth, patients


@asynccontextmanager
async def lifespan(app: FastAPI):
    await create_indexes()
    yield
    await close_client()


app = FastAPI(
    title="API Clínica Dental",
    version="1.0.0",
    description=(
        "Backend de demostración para una clínica dental.\n\n"
        "**Cómo probar desde Swagger:**\n"
        "1. `POST /auth/login` con `admin` / `admin123` (usuario creado por `seed.py`).\n"
        "2. Copiar el `access_token` de la respuesta.\n"
        "3. Pulsar **Authorize** arriba a la derecha y pegarlo.\n"
        "4. Los endpoints de pacientes y citas ya responden."
    ),
    lifespan=lifespan,
)

# Abierto para la demo. Restringir a los orígenes reales antes de exponer esto.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(patients.router)
app.include_router(appointments.router)


@app.get("/health", tags=["Estado"], summary="Comprobar API y conexión a Mongo")
async def health() -> dict[str, str]:
    try:
        await get_client().admin.command("ping")
        return {"status": "ok", "database": "ok"}
    except Exception as exc:
        return {"status": "ok", "database": f"error: {exc}"}


@app.get("/", include_in_schema=False)
async def root() -> dict[str, str]:
    return {"docs": "/docs", "redoc": "/redoc", "health": "/health"}
