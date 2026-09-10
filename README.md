# API Clínica Dental — demo

Backend de demostración con **FastAPI + MongoDB**: CRUD de pacientes, gestión de citas, autenticación JWT y documentación Swagger.

## Requisitos

- Python 3.11+ (probado con 3.13)
- Docker Desktop (para MongoDB)

## Puesta en marcha

```powershell
# 1. Base de datos
docker compose up -d

# 2. Entorno virtual
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt

# 3. Configuración
copy .env.example .env      # ajustar JWT_SECRET si se desea

# 4. Datos de ejemplo
.\.venv\Scripts\python seed.py

# 5. Servidor
.\.venv\Scripts\python -m uvicorn app.main:app --reload
```

| Servicio | URL |
|---|---|
| Swagger UI | http://localhost:8000/docs |
| ReDoc | http://localhost:8000/redoc |
| Health check | http://localhost:8000/health |
| Mongo Express | http://localhost:8081 |

## Cómo probar en Swagger

1. `POST /auth/login` → usuario `admin`, contraseña `admin123`.
2. Copiar el `access_token` de la respuesta.
3. Pulsar **Authorize** (arriba a la derecha) y pegarlo.
4. Los endpoints de pacientes y citas ya responden.

Usuarios sembrados: `admin` / `admin123` (rol admin) y `recepcion` / `recepcion123` (rol staff).

## Endpoints

**Autenticación**

| Método | Ruta | Descripción |
|---|---|---|
| POST | `/auth/register` | Crear usuario (409 si el username existe) |
| POST | `/auth/login` | Devuelve un JWT (401 si las credenciales fallan) |
| GET | `/auth/me` | Usuario autenticado |

**Pacientes** (requieren token)

| Método | Ruta | Descripción |
|---|---|---|
| POST | `/patients` | Crear (409 si el documento está repetido) |
| GET | `/patients` | Listar con `q`, `skip`, `limit` |
| GET | `/patients/{id}` | Obtener uno |
| PUT | `/patients/{id}` | Actualización parcial |
| DELETE | `/patients/{id}` | Eliminar; borra sus citas en cascada |

**Citas** (requieren token)

| Método | Ruta | Descripción |
|---|---|---|
| POST | `/appointments` | Agendar (409 si el dentista ya está ocupado) |
| GET | `/appointments` | Filtros: `patient_id`, `dentist_id`, `status`, `date_from`, `date_to` |
| GET | `/appointments/{id}` | Obtener una |
| PUT | `/appointments/{id}` | Actualizar; revalida solapamiento |
| PATCH | `/appointments/{id}/status` | `scheduled` / `completed` / `cancelled` |
| DELETE | `/appointments/{id}` | Eliminar |

## Regla de negocio: solapamiento

Al crear o modificar una cita se rechaza con **409** si ese dentista ya tiene otra cita cuyo rango `[inicio, inicio + duración)` se cruza con el nuevo. Las citas **canceladas liberan el horario**. La comprobación vive en `_assert_no_overlap()` en `app/routers/appointments.py`.

## Estructura

```
app/
├── main.py          # app FastAPI, routers, metadata de Swagger, /health
├── config.py        # settings desde .env
├── database.py      # cliente Motor + índices
├── models.py        # schemas Pydantic
├── security.py      # bcrypt, JWT, dependencia get_current_user
└── routers/         # auth.py, patients.py, appointments.py
seed.py              # datos de ejemplo (idempotente)
docker-compose.yml   # mongo + mongo-express
```

## Despliegue en Coolify

`docker-compose.coolify.yml` levanta tres servicios: `api` (construida desde el `Dockerfile`), `mongo` y `mongo-express`. Ningún puerto se publica al host — enruta el proxy de Coolify.

**Pasos**

1. En Coolify: **+ New** → **Docker Compose** y apuntar al repositorio.
2. Indicar `docker-compose.coolify.yml` como archivo de compose.
3. Desplegar. Coolify genera y persiste los secretos en el primer arranque.
4. En **Environment Variables** aparecen los valores generados, incluidos los dominios y el usuario/contraseña de mongo-express.

**Variables mágicas de Coolify**

No hay secretos en el repositorio; Coolify los genera solo:

| Variable | Uso |
|---|---|
| `SERVICE_FQDN_API_8000` | Dominio + TLS para la API |
| `SERVICE_FQDN_MONGOEXPRESS_8081` | Dominio + TLS para mongo-express |
| `SERVICE_USER_MONGO` / `SERVICE_PASSWORD_MONGO` | Credenciales root de Mongo |
| `SERVICE_USER_MONGOEXPRESS` / `SERVICE_PASSWORD_MONGOEXPRESS` | Basic auth de mongo-express |
| `SERVICE_BASE64_64_JWT` | `JWT_SECRET` |
| `SERVICE_BASE64_64_MEXPRESSCOOKIE` / `..._MEXPRESSSESSION` | Secretos de cookie/sesión de mongo-express |

Opcionales, con valor por defecto: `MONGO_DB` (`clinica`) y `ACCESS_TOKEN_EXPIRE_MINUTES` (`60`).

**Sembrar datos tras el despliegue**

`seed.py` **borra las colecciones** antes de insertar. Solo para una demo recién creada, nunca sobre datos reales. Desde el terminal del contenedor en Coolify:

```bash
python seed.py
```

**mongo-express**

Va con basic auth (`ME_CONFIG_BASICAUTH=true`) y credenciales generadas — sin eso el panel quedaría abierto a internet con acceso total a la base. Aun así da control completo sobre los datos: si no hace falta para la demo, lo más seguro es eliminar ese servicio del compose. Si se deja, conviene además restringirlo por IP en el proxy.

## Alcance y backlog

Esta demo escaló su modelo de datos a partir de `erd_scaled_mongo.md` (ERD 100% Mongo, ~25 colecciones). De esa ampliación, esta etapa implementó:

- **Odontólogos + agenda**: CRUD de odontólogos (`/dentists`), horario recurrente semanal (`work_schedule`) y excepciones puntuales (`schedule_exceptions`); las citas ahora referencian `dentist_id` y validan solapamiento **y** disponibilidad de horario.
- **Historia clínica + odontograma**: CRUD de registros clínicos (`/clinical-records`) con entradas de odontograma por pieza FDI; catálogo de tratamientos (`/treatments`) y planes de tratamiento (`/treatment-plans`) con total estimado calculado.

Quedan pendientes para una siguiente etapa (documentados en `erd_scaled_mongo.md`, no implementados aún):

- Multi-sede y RBAC completo (permisos granulares por rol/sede).
- Facturación y pagos.
- Inventario y proveedores.
- Notificaciones (recordatorios de cita) y auditoría.
- Reseñas/feedback de pacientes.
- Lista de espera (waitlist).
- Prescripciones.

**Endpoints**

| Método | Ruta | Descripción |
|---|---|---|
| POST/GET | `/dentists` | Crear / listar (`q`, `is_active`) |
| GET/PUT/DELETE | `/dentists/{id}` | Obtener / actualizar / eliminar (409 si tiene citas activas) |
| POST/GET | `/clinical-records` | Crear / listar (`patient_id`, `dentist_id`) |
| GET/PUT/DELETE | `/clinical-records/{id}` | Obtener / actualizar / eliminar |
| POST/GET | `/treatments` | Crear / listar (`q`, `category`, `is_active`) |
| GET/PUT/DELETE | `/treatments/{id}` | Obtener / actualizar / eliminar |
| POST/GET | `/treatment-plans` | Crear / listar (`patient_id`, `dentist_id`) |
| GET/PUT/DELETE | `/treatment-plans/{id}` | Obtener / actualizar / eliminar |

`GET /appointments` ahora también filtra por `dentist_id` (antes `dentist_name`); `AppointmentOut` conserva `dentist_name` como snapshot desnormalizado al momento de agendar.

## Notas para producción

Esto es una demo; antes de exponerlo habría que:

- Cerrar `POST /auth/register` (hoy es público) o exigir rol admin.
- Poner un `JWT_SECRET` real y fuera del repo — el `.env` incluido trae uno de desarrollo.
- Restringir el CORS (`allow_origins=["*"]` en `app/main.py`) a los orígenes reales.
- Cambiar las credenciales por defecto de Mongo y no publicar el puerto 27017.
- Quitar `mongo-express`, que corre sin autenticación.
