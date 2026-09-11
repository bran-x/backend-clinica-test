import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .database import close_client, create_indexes, get_client
from .routers import appointments, auth, clinical_records, dentists, patients, treatment_plans, treatments

logger = logging.getLogger("clinica")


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
app.include_router(dentists.router)
app.include_router(appointments.router)
app.include_router(clinical_records.router)
app.include_router(treatments.router)
app.include_router(treatment_plans.router)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Evita que errores no controlados (p. ej. del driver de Mongo) filtren detalles internos.

    FastAPI ya convierte `HTTPException` a su propia respuesta antes de llegar aquí, así que
    este handler solo se dispara para excepciones realmente inesperadas.
    """
    logger.exception("Error no controlado en %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Error interno del servidor"},
    )


@app.get("/health", tags=["Estado"], summary="Comprobar API y conexión a Mongo")
async def health() -> JSONResponse:
    try:
        await get_client().admin.command("ping")
        return JSONResponse(status_code=status.HTTP_200_OK, content={"status": "ok", "database": "ok"})
    except Exception as exc:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "error", "database": f"error: {exc}"},
        )


@app.get("/", include_in_schema=False)
async def root() -> dict[str, str]:
    return {"docs": "/docs", "redoc": "/redoc", "health": "/health"}
