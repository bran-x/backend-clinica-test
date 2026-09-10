# Diccionario de datos — backend-clinica (Mongo escalado)

Descripcion tecnica de cada coleccion definida en [erd_scaled_mongo.dbml](erd_scaled_mongo.dbml).
Motor: MongoDB. Sin FKs reales — refs validadas en capa app (Pydantic/Motor).

---

## Organizacion / multi-sede

### `clinics`
Sede/local de la clinica. Raiz de particionamiento multi-tenant (casi todo cuelga de `clinic_id`).

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `name` | string | requerido |
| `tax_id` | string | unique, RUC/NIT |
| `address`, `phone`, `email` | string | |
| `timezone` | string | default `America/Lima` |
| `is_active` | bool | soft-disable de sede |
| `created_at` | datetime | |

**Indexes**: `tax_id` unique.

---

### `rooms`
Consultorio/silla fisica de una sede. Usado pa evitar doble-booking de espacio en `appointments`.

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `clinic_id` | ObjectId | ref `clinics` |
| `name` | string | ej "Consultorio 1" |
| `equipment_notes` | string | |
| `is_active` | bool | |

**Indexes**: `clinic_id`.

---

## Usuarios / auth / RBAC

### `roles`
Catalogo chico de roles del sistema, cacheable en memoria de la app.

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `name` | string | unique: admin, dentist, hygienist, receptionist, accountant |
| `permissions` | array\<string\> | codigos embebidos, ej `["patients.read","invoices.void"]` |

**Indexes**: `name` unique.

---

### `users`
Cuenta de staff interno (no pacientes). Auth + autorizacion.

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `clinic_id` | ObjectId | sede base, ref `clinics` |
| `username` | string | unique |
| `email` | string | unique |
| `password_hash` | string | bcrypt/argon2, nunca plano |
| `full_name` | string | |
| `phone` | string | |
| `status` | enum | `active\|suspended\|invited` |
| `roles` | array\<{role_id, clinic_id}\> | embebido — rol puede variar por sede si user rota de local |
| `mfa_enabled` | bool | |
| `last_login_at` | datetime | |
| `created_at`, `updated_at` | datetime | |

**Indexes**: `username` unique, `email` unique.
**Nota**: `roles` embebido en vez de coleccion `user_roles` porque cardinalidad por user es baja (pocas filas, no crece sin limite).

---

### `refresh_tokens`
Sesiones de refresh JWT. Alta rotacion, volumen medio-alto.

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `user_id` | ObjectId | ref `users` |
| `token_hash` | string | hash del token, nunca el token crudo |
| `expires_at` | datetime | **TTL index** recomendado pa auto-purga |
| `revoked_at` | datetime | null si vigente |
| `created_at` | datetime | |

**Indexes**: `user_id`; TTL en `expires_at`.

---

## Odontologos / disponibilidad

### `specialties`
Catalogo chico: Ortodoncia, Endodoncia, Periodoncia, etc.

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `name` | string | unique |

---

### `dentists`
Perfil profesional que extiende un `users` con `role=dentist`.

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `user_id` | ObjectId | unique, ref `users` (1-1) |
| `license_number` | string | unique, colegiatura |
| `bio` | string | |
| `color_hex` | string | color en calendario UI |
| `specialty_ids` | array\<ObjectId\> | embebido, ref `specialties` |
| `work_schedule` | array\<{weekday, start_time, end_time, clinic_id}\> | horario recurrente semanal, embebido |
| `schedule_exceptions` | array\<{date, is_available, reason}\> | vacaciones/licencias, embebido |

**Indexes**: `user_id` unique, `license_number` unique.
**Nota**: horario embebido porque se lee siempre junto con el dentista (calculo de slots disponibles); no se consulta standalone.

---

## Pacientes

### `insurance_providers`
Catalogo chico de aseguradoras/convenios.

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `name` | string | unique |
| `contact_info` | string | |

---

### `patients`
Entidad central clinica. Todo historial cuelga de aca.

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `clinic_id` | ObjectId | ref `clinics` |
| `first_name`, `last_name` | string | requeridos |
| `document_type` | string | DNI, CE, pasaporte |
| `document_id` | string | requerido |
| `email`, `phone` | string | |
| `birth_date` | date | |
| `gender` | string | |
| `address` | string | |
| `emergency_contact_name`, `emergency_contact_phone` | string | |
| `blood_type` | string | |
| `allergies` | string | texto libre o lista, atencion clinica critica |
| `medical_conditions` | string | |
| `notes` | string | |
| `referred_by` | string | canal de adquisicion |
| `tags` | array\<string\> | embebido, ej `["VIP","moroso"]` |
| `insurances` | array\<{insurance_provider_id, policy_number, coverage_notes, valid_until}\> | embebido |
| `created_at`, `updated_at` | datetime | |

**Indexes**: `(clinic_id, document_id)` unique compuesto, `(last_name, first_name)` pa busqueda alfabetica.
**Nota**: `tags` e `insurances` embebidos por baja cardinalidad (pocos elementos, no crecen sin limite).

---

### `patient_documents`
Archivos adjuntos del paciente (radiografias, consentimientos, escaneos de ID).

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `patient_id` | ObjectId | ref `patients` |
| `uploaded_by` | ObjectId | ref `users` |
| `file_url` | string | ubicacion en storage (S3/GCS), no el binario |
| `file_type` | string | `xray\|consent_form\|id_scan` |
| `description` | string | |
| `created_at` | datetime | |

**Indexes**: `patient_id`.
**Nota**: coleccion propia (no embebida) — puede crecer sin limite y son binarios grandes; Mongo doc cap es 16MB.

---

## Citas

### `appointments`
Cita/turno agendado. Entidad transaccional de mayor trafico junto con `patients`.

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `clinic_id` | ObjectId | ref `clinics` |
| `patient_id` | ObjectId | ref `patients` |
| `dentist_id` | ObjectId | ref `dentists` |
| `room_id` | ObjectId | ref `rooms`, opcional |
| `status` | enum | `scheduled\|confirmed\|checked_in\|in_progress\|completed\|cancelled\|no_show` |
| `starts_at` | datetime | requerido |
| `duration_minutes` | int | default 30 |
| `reason` | string | requerido |
| `cancellation_reason` | string | solo si status=cancelled |
| `reminders` | array\<{channel, scheduled_for, sent_at, status}\> | embebido |
| `created_by` | ObjectId | ref `users` |
| `created_at`, `updated_at` | datetime | |

**Indexes**: `(dentist_id, starts_at)` pa choque de agenda, `(room_id, starts_at)` pa choque de sala, `patient_id`.

---

### `waitlist_entries`
Pacientes esperando cupo cuando agenda esta llena.

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `clinic_id` | ObjectId | ref `clinics` |
| `patient_id` | ObjectId | ref `patients` |
| `dentist_id` | ObjectId | opcional, ref `dentists` |
| `desired_from`, `desired_to` | date | ventana de disponibilidad deseada |
| `notes` | string | |
| `status` | enum | `open\|matched\|closed` |
| `created_at` | datetime | |

**Indexes**: `(clinic_id, status)`.

---

## Historia clinica / odontograma

### `teeth`
Catalogo estatico de piezas dentales, notacion FDI (11-48).

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `fdi_code` | string | unique |
| `name` | string | |

**Nota**: candidato a vivir como constante en codigo en vez de coleccion (32 filas fijas, nunca cambian).

---

### `clinical_records`
Nota de evolucion clinica de una visita/consulta.

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `patient_id` | ObjectId | ref `patients` |
| `appointment_id` | ObjectId | opcional, ref `appointments` |
| `dentist_id` | ObjectId | ref `dentists` |
| `chief_complaint` | string | motivo de consulta |
| `diagnosis` | string | |
| `notes` | string | |
| `odontogram_entries` | array\<{tooth_fdi, surface, condition, notes}\> | embebido |
| `created_at` | datetime | |

**Indexes**: `patient_id`, `appointment_id`.
**Nota**: odontograma embebido porque siempre se lee/escribe junto con el registro clinico que lo origino.

---

## Catalogo clinico / tratamientos

### `treatments`
Catalogo de procedimientos ofrecidos (limpieza, resina, extraccion, etc).

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `category` | string | Preventivo, Restaurativo, Cirugia, Estetica |
| `code` | string | unique, codigo interno tipo CDT |
| `name` | string | requerido |
| `description` | string | |
| `default_price` | decimal | requerido |
| `default_duration_minutes` | int | default 30 |
| `is_active` | bool | soft-disable |

**Indexes**: `code` unique.

---

### `treatment_plans`
Plan de tratamiento propuesto/aceptado pa un paciente, agrupa varios procedimientos.

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `patient_id` | ObjectId | ref `patients` |
| `dentist_id` | ObjectId | ref `dentists` |
| `title` | string | requerido |
| `status` | enum | `proposed\|accepted\|in_progress\|completed\|cancelled` |
| `total_estimated` | decimal | suma de items |
| `items` | array\<{treatment_id, tooth_fdi, quantity, unit_price, status, appointment_id}\> | embebido |
| `created_at` | datetime | |

**Indexes**: `patient_id`.

---

### `medications`
Catalogo chico de farmacos pa prescripcion.

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `name` | string | unique |
| `default_dosage` | string | |

---

### `prescriptions`
Receta emitida a un paciente.

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `patient_id` | ObjectId | ref `patients` |
| `dentist_id` | ObjectId | ref `dentists` |
| `clinical_record_id` | ObjectId | opcional, ref `clinical_records` |
| `issued_at` | datetime | requerido |
| `notes` | string | |
| `items` | array\<{medication_id, dosage, frequency, duration_days, instructions}\> | embebido |

**Indexes**: `patient_id`.

---

## Facturacion / pagos

### `invoices`
Comprobante de cobro. Incluye items y pagos recibidos embebidos.

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `clinic_id` | ObjectId | ref `clinics` |
| `patient_id` | ObjectId | ref `patients` |
| `invoice_number` | string | unique, correlativo fiscal |
| `status` | enum | `draft\|issued\|paid\|partially_paid\|void` |
| `subtotal`, `tax_amount`, `total` | decimal | requeridos |
| `items` | array\<{treatment_plan_item_ref, description, quantity, unit_price, total}\> | embebido |
| `payments` | array\<{payment_method, amount, paid_at, reference_code, received_by}\> | embebido |
| `issued_at`, `due_at` | datetime | |
| `created_at` | datetime | |

**Indexes**: `invoice_number` unique, `patient_id`, `(clinic_id, status)`.
**Nota**: `payments` embebido asumiendo pocos pagos por factura; si el negocio pasa a pagos parciales muy frecuentes (>~20 por invoice) migrar a coleccion propia.

---

## Inventario / proveedores

### `suppliers`
Proveedor de insumos.

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `name` | string | requerido |
| `contact_info` | string | |
| `tax_id` | string | |

---

### `inventory_items`
Insumo/material de stock (guantes, anestesia, resinas, etc).

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `clinic_id` | ObjectId | ref `clinics` |
| `name` | string | requerido |
| `sku` | string | unique |
| `unit` | string | unidad, caja, ml |
| `reorder_level` | int | umbral de reposicion |
| `current_stock` | int | contador cacheado, fuente de verdad es `inventory_transactions` |

**Indexes**: `sku` unique, `clinic_id`.

---

### `inventory_transactions`
Movimiento de stock (entrada/salida/ajuste). Alto volumen, historico inmutable.

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `inventory_item_id` | ObjectId | ref `inventory_items` |
| `type` | enum | `in\|out\|adjustment` |
| `quantity` | int | requerido |
| `reason` | string | compra, uso en tratamiento, merma |
| `related_appointment_id` | ObjectId | opcional, ref `appointments` |
| `created_by` | ObjectId | ref `users` |
| `created_at` | datetime | |

**Indexes**: `inventory_item_id`, `created_at`.
**Nota**: coleccion propia — no embebida en `inventory_items` porque crece sin limite (append-only log).

---

### `purchase_orders`
Orden de compra a proveedor.

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `supplier_id` | ObjectId | ref `suppliers` |
| `clinic_id` | ObjectId | ref `clinics` |
| `status` | enum | `pending\|received\|cancelled` |
| `items` | array\<{inventory_item_id, quantity, unit_cost}\> | embebido |
| `ordered_at`, `received_at` | datetime | |

**Indexes**: `supplier_id`, `(clinic_id, status)`.

---

## Notificaciones / auditoria / feedback

### `notifications`
Cola/historico de notificaciones enviadas (a staff o paciente). Alto volumen.

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `user_id` | ObjectId | destinatario interno, null si es a paciente |
| `patient_id` | ObjectId | destinatario paciente, null si es interno |
| `channel` | enum | `sms\|email\|whatsapp\|push\|in_app` |
| `title`, `body` | string | |
| `status` | enum | `pending\|sent\|failed\|read` |
| `sent_at` | datetime | |
| `created_at` | datetime | |

**Indexes**: `(user_id, status)`, `(patient_id, status)`.
**Nota**: candidata a TTL index pa expirar notificaciones viejas (ej >180 dias) y controlar tamano de coleccion.

---

### `audit_logs`
Bitacora de cambios sobre entidades sensibles (compliance/trazabilidad).

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `user_id` | ObjectId | quien hizo la accion, null si es sistema |
| `entity_type` | string | `patient\|appointment\|invoice\|...` |
| `entity_id` | ObjectId | id de la entidad afectada |
| `action` | enum | `create\|update\|delete\|void` |
| `changes_json` | string | diff serializado (before/after) |
| `created_at` | datetime | |

**Indexes**: `(entity_type, entity_id)`, `created_at`.
**Nota**: alto volumen — evaluar capped collection o TTL segun politica de retencion legal.

---

### `reviews`
Calificacion/feedback del paciente sobre una atencion.

| Campo | Tipo | Notas |
|---|---|---|
| `_id` | ObjectId | PK |
| `patient_id` | ObjectId | ref `patients` |
| `appointment_id` | ObjectId | opcional, ref `appointments` |
| `rating` | int | 1-5 |
| `comment` | string | |
| `created_at` | datetime | |

**Indexes**: `patient_id`.

---

## Reglas generales de diseno aplicadas

1. **Embed vs ref**: se embebe cuando la subcoleccion tiene cardinalidad baja y siempre se lee junto al padre (roles de user, items de invoice, horario de dentist). Se referencia cuando el volumen crece sin limite o se consulta standalone (audit_logs, inventory_transactions, patient_documents, notifications).
2. **Sin FKs reales**: toda integridad referencial se valida en la capa app (Pydantic models + servicios), como ya hace `models.py` con `patient_id`.
3. **Multi-tenant por `clinic_id`**: casi toda coleccion transaccional carga `clinic_id` pa filtrar por sede sin joins.
4. **TTL candidatas**: `refresh_tokens.expires_at`, `notifications.created_at`, posible `audit_logs.created_at` segun retencion legal.
5. **Catalogos chicos** (`roles`, `specialties`, `insurance_providers`, `medications`, `teeth`, `payment_methods`-embebido): baja escritura, alta lectura, buenos candidatos a cache en memoria de la app.
