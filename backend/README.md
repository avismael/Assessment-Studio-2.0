# Backend · F0

Con Python 3.14.8 y uv 0.13.7, desde `backend/`:

```sh
uv sync --locked
uv run --locked uvicorn app.main:app --host 127.0.0.1
```

`GET http://127.0.0.1:8000/health` devuelve HTTP 200 y `{"status":"ok"}`. Solo indica que el proceso responde; no verifica PostgreSQL ni dependencias externas. `/openapi.json` describe la API disponible. `contracts/openapi.yaml` conserva la propuesta de negocio, no los endpoints operativos.

Checks: `uv run --locked ruff check .` y `uv run --locked pytest`. En F0 no hay migraciones ni endpoints de negocio.

## Migración inicial · F1 en desarrollo

Con PostgreSQL 17 descartable, configurá `DATABASE_URL` como `postgresql+psycopg://…` mediante el entorno, fuera de Git. Desde `backend/`:

```sh
uv sync --locked
uv run --locked alembic upgrade head --sql
uv run --locked alembic upgrade head
uv run --locked alembic current
```

La revisión `0001_identity` crea instituciones, usuarios, membresías y persistencia para sesiones revocables, sin datos de ejemplo. Ejecutala como operación separada del arranque de la API. `downgrade base` elimina esas tablas: usalo únicamente en una base descartable.

Para verificar la migración, asigná `TEST_DATABASE_URL` a un PostgreSQL descartable y corré `uv run --locked pytest`. La prueba crea y elimina su propio esquema; sin esa variable se omite. La demo web de F1 no está disponible todavía.

## Sesiones de personal · F1 en desarrollo

Para usar los endpoints se requiere PostgreSQL y una institución, cuenta y
membresía sintéticas ya provisionadas. Ejecutá `alembic upgrade head` con
`DATABASE_URL` y configurá `AUTH_ORIGIN` con el origen HTTPS exacto que sirve
la aplicación (sin barra final). No desactives la cookie Secure para una demo.

Si la URL no se puede interpretar o no usa `postgresql+psycopg`, `/health`
sigue disponible como señal de vida del proceso. Las operaciones de personal
que necesitan la base devuelven `503 staff_unavailable` sin publicar la URL.

| Ruta bajo `/api/v1` | Contrato |
|---|---|
| `POST /auth/login` | JSON con `email`, `password`, `tenant_id`; encabezado `Origin`. Devuelve sesión y cookie segura. |
| `GET /auth/me` | Devuelve `user_id`, `tenant_id`, `roles` y `csrf_token` para la sesión actual. |
| `POST /auth/logout` | Cookie, `Origin` y `X-CSRF-Token`; devuelve 204 e invalida la sesión. |
| `GET /tenants/{tenant_id}/permissions` | Devuelve `tenant_id` y `roles` de la sesión. Otra institución devuelve 404. No autoriza acceso a recursos individuales. |

La contraseña usa Argon2id. La sesión dura hasta ocho horas y las solicitudes
revalidan los roles vigentes. El límite inicial es de diez intentos por origen
de red en sesenta segundos, compartido entre procesos por PostgreSQL; tras
excederlo la API devuelve 429 con `Retry-After`. Configurá como confiables
solo los proxies controlados, y no registres cookies, cabeceras CSRF ni cuerpos
de login. Los flujos de alta e invitación quedan para T3.

Prueba reproducible con PostgreSQL descartable y `TEST_DATABASE_URL`:
`uv run --locked pytest tests/test_staff_auth.py`. Para la política de
alcance, ver [ADR 0009](../docs/adr/0009-staff-sessions-f1.md).

## Base de grupos y materias · T3 en desarrollo

La revisión `0003_academic_groups` añade `subjects` y `groups` sin modificar
los datos de identidad. Las materias tienen códigos únicos por institución, y
PostgreSQL rechaza que un grupo se vincule con una materia de otra institución.
El propietario referencia un usuario; la API de grupos deberá comprobar
además su membresía y permisos vigentes, sin impedir la revocación de una
membresía ni conceder acceso por el mero vínculo de propiedad.

El esquema todavía no añade endpoints, nóminas ni una demo. Para verificarlo
con PostgreSQL descartable y `TEST_DATABASE_URL`:
`uv run --locked pytest tests/test_academic_migration.py`.

### API de materias y grupos

Todas las rutas toman la institución de la sesión y no del cuerpo. Una ruta con
otra institución devuelve `404`. Las escrituras exigen `Origin` exacto y
`X-CSRF-Token` de la sesión; sin ellos devuelven `403`.

| Ruta bajo `/api/v1/tenants/{tenant_id}` | Permiso |
|---|---|
| `GET /subjects` | Cualquier miembro con sesión vigente. |
| `POST /subjects` | Administrador de la institución. `409` si el código ya existe. |
| `GET /groups` | Administrador y dirección ven todos; docente ve solo los propios. |
| `POST /groups` | Administrador y docente. El propietario es quien crea el grupo. |

Docente y administrador crean grupos con una materia existente de su
institución. Supervisor y comité no reciben acceso a grupos en F1 porque el
modelo de asignación por recurso todavía no existe. Las invitaciones,
membresías administradas, nóminas y la demo web siguen pendientes. Un grupo
duplicado con la misma materia, año, grado y sección no está bloqueado aún.

### Nómina CSV

`POST /api/v1/tenants/{tenant_id}/groups/{group_id}/imports?mode=preview|confirm`
recibe un cuerpo `text/csv` UTF-8 con cabecera `nie,first_name,last_name`
(los nombres no distinguen mayúsculas ni espacios), hasta 1000 filas y 1 MiB.
El NIE se conserva como texto, incluidos los ceros iniciales. `preview` no
escribe y señala filas inválidas o duplicadas; `confirm` con cualquier error
devuelve `422` sin escribir nada. La confirmación es una sola transacción e
idempotente: repetirla no duplica estudiantes ni inscripciones. Si se repite
con nombres corregidos para un NIE existente, actualiza el nombre y la
respuesta refleja lo guardado. Docente y administrador pueden importar; el
docente solo en un grupo propio. El resto de roles recibe `403`.

### Adecuaciones

`GET /api/v1/tenants/{tenant_id}/groups/{group_id}/enrollments` lista la
nómina con su adecuación. `PUT .../enrollments/{student_id}/accommodation`
guarda `extra_time_percent` (0–100) y `read_aloud` (booleano). No se admite
ningún campo de diagnóstico: un campo extra devuelve `422`. Administrador y
docente propietario pueden editar; dirección y administrador pueden leer;
otros roles reciben `403`. F1 guarda la configuración; aplicarla a un intento
real corresponde a F2.

Limitaciones conocidas de este corte: el listado devuelve hasta 200 grupos sin
paginación; un grupo creado por administrador queda a nombre de ese
administrador hasta que exista asignación docente; retirar una membresía
invalida el acceso en la siguiente solicitud, pero la administración de
membresías aún no existe. Al implementarla, deberá revocar las sesiones
explícitamente.

### Currículo versionado

La revisión `0006_curriculum` añade el catálogo mínimo por institución:
`curriculum_versions` (materia, etiqueta y versión 1–999, única por institución
y materia), `curriculum_units`, `curriculum_objectives` y
`curriculum_indicators`. Las claves foráneas compuestas impiden enlazar
registros de otra institución. No guarda datos personales ni de diagnóstico.

| Ruta bajo `/api/v1/tenants/{tenant_id}` | Permiso |
|---|---|
| `GET /curriculum` | Cualquier miembro con sesión vigente. |
| `POST /curriculum` | Administrador. `409 curriculum_version_exists` si la versión ya existe; `404 subject_not_found` si la materia es de otra institución. |
| `GET /curriculum/{version_id}` | Cualquier miembro con sesión vigente; devuelve unidades con sus objetivos e indicadores. |
| `POST /curriculum/{version_id}/units` | Administrador. `409 unit_exists` si el código se repite en la versión. |
| `POST /curriculum/units/{unit_id}/objectives` | Administrador. |
| `POST /curriculum/objectives/{objective_id}/indicators` | Administrador. |
| `PATCH /curriculum/{version_id}` | Administrador; cambia `label`. |
| `PATCH /curriculum/units/{unit_id}` | Administrador; cambia `code` o `name` (al menos uno). `409 unit_exists` si el código se repite. |
| `PATCH /curriculum/objectives/{objective_id}` | Administrador; cambia `statement`. |
| `PATCH /curriculum/indicators/{indicator_id}` | Administrador; cambia `statement`. |

Los cuerpos admiten `label` (1–100), `version` (1–999), `code`
(`^[A-Z0-9-]{1,32}$`), `name` (1–160), `statement` (1–500) y `position`
(0–999); un campo extra devuelve `422`. Los modelos de entrada son estrictos:
no aceptan cadenas numéricas ni booleanos donde se espera un número. Un padre
de otra institución o inexistente devuelve el mismo `404` que un identificador
desconocido. Las escrituras exigen `Origin` exacto y `X-CSRF-Token` de la
sesión. F1 permite alta y edición de etiquetas, códigos, nombres y enunciados,
sin borrado ni publicación; referenciar la versión desde un ítem de examen
corresponde a F2.

Con PostgreSQL descartable y `TEST_DATABASE_URL`:
`uv run --locked pytest tests/test_curriculum_migration.py tests/test_curriculum_api.py`.

## Instituciones e invitaciones · T6

F1 crea instituciones y suma personal sin panel de plataforma ni envío de correo:
un operador ejecuta un CLI y un administrador institucional emite un token de un
solo uso.

### Alta de institución

Después de `alembic upgrade head`, desde `backend/`:

```sh
CREATE_TENANT=1 DATABASE_URL='postgresql+psycopg://…' \
  uv run --locked python scripts/create_tenant.py \
  --slug acme --name "Academia Norte" --admin-email admin@example.test
```

El script exige `CREATE_TENANT=1`, rechaza `APP_ENV=production`, valida
`^[a-z0-9-]{2,63}$` y un correo básico. En una sola transacción crea la
institución, el primer usuario y su membresía `admin`. Imprime el ID de
institución, el ID de usuario y una contraseña aleatoria **una vez**; no la
guarda. Un slug o correo existente falla sin dejar filas parciales.

### Invitaciones

| Ruta bajo `/api/v1` | Contrato |
|---|---|
| `GET /tenants/{tenant_id}/invitations` | Solo administrador; lista `id`, `email`, `role`, `created_at`, `expires_at` y `accepted_at`. Otra institución devuelve `404`. |
| `POST /tenants/{tenant_id}/invitations` | Solo administrador; cuerpo `{email, role}`. Devuelve el token una vez. Exige `Origin` exacto y `X-CSRF-Token`. |
| `POST /auth/invitations/accept` | Público; cuerpo `{token, password}`. Crea o reutiliza el usuario, agrega solo la membresía invitada y devuelve `{tenant_id,email,roles}` sin sesión. |

Los roles invitables son `director`, `teacher`, `supervisor`, `committee` y
`curator`; `admin` no se invita por API. El correo se normaliza a minúsculas y
el token de 43 caracteres solo se guarda como digest SHA-256, con vencimiento a
siete días. La aceptación exige contraseña de 12 a 1024 caracteres, comparte el
límite de intentos por origen con el login y responde `401 invalid_invitation`
para token ausente, vencido, usado o usuario deshabilitado, sin revelar si el
correo existe. Un miembro activo con ese rol devuelve `409 membership_exists` y
una invitación pendiente duplicada `409 invitation_exists`. Aceptar no emite
sesión: el usuario inicia sesión después. Correo automático, borrado y
reemisión de invitaciones quedan fuera de F1.

Tokens, contraseñas y digests no se registran. Con PostgreSQL descartable y
`TEST_DATABASE_URL`:
`uv run --locked pytest tests/test_invitations_migration.py tests/test_invitations_api.py tests/test_create_tenant.py`.

## Banco de preguntas · F2 T1

La revisión `0008_questions` añade `questions` y `question_versions`. Cada
pregunta tiene institución, materia y docente propietario; cada versión guarda
tipo, enunciado, cuerpo, clave, puntos, Bloom, dificultad y tags. Las claves
foráneas compuestas impiden mezclar instituciones y una restricción única evita
repetir el número de versión. Editar crea una versión nueva: no existe endpoint
para modificar una versión ni para borrar preguntas.

| Ruta bajo `/api/v1/tenants/{tenant_id}` | Permiso |
|---|---|
| `GET /questions` | Docente ve solo las propias; administrador y dirección ven todas. Devuelve resúmenes. |
| `POST /questions` | Solo docente. Crea la pregunta y su versión 1 en una transacción. |
| `GET /questions/{id}` | Docente propietario recibe la versión completa con clave; administrador y dirección, solo resumen; otro docente recibe `404`. |
| `POST /questions/{id}/versions` | Solo docente propietario; crea la versión siguiente sin tocar las anteriores. |
| `GET /questions/{id}/versions/{n}` | Mismo alcance que el detalle: clave solo para el docente propietario. |

Los resúmenes exponen `id`, `subject_id`, `type`, `stem`, `points`, `bloom`,
`difficulty`, `tags`, `version` y `created_at`; nunca `answer_key` ni `body`.
Un docente no propietario recibe `404`; supervisión, comité, curaduría y
cualquier otro rol reciben `403`. Otra institución en la ruta o una pregunta o
materia de otra institución devuelven `404`. Si una sesión acumula `admin` o
`director` junto con `teacher`, prevalece la vista resumida y nunca recibe
`answer_key`. Las escrituras exigen `Origin` exacto y `X-CSRF-Token`; un campo
extra devuelve `422`.

Los filtros de `GET /questions` son `subject_id`, `type`, `bloom`, `difficulty`
y `tag` (coincidencia exacta de etiqueta); se combinan con AND y el orden es
estable por fecha de versión e `id`. `points` viaja como cadena decimal exacta
con dos decimales, por ejemplo `"2.50"`.

| Tipo | `body` | `answer_key` |
|---|---|---|
| `single_choice` | `options` (2–20) | `correct`: un id de opción |
| `multiple_choice` | `options` (2–20) | `correct`: 2–20 ids únicos, subconjunto |
| `true_false` | `{}` | `correct`: booleano |
| `short_answer` | `{}` | `accepted` (1–20, únicos) y `case_sensitive` |
| `numeric` | `{}` | `value` y `tolerance` como cadenas decimales; tolerancia ≥ 0 |
| `fill_blank` | `blanks` (1–10) | un arreglo aceptado por espacio y `case_sensitive`; el enunciado contiene `{{id}}` una vez por espacio |
| `matching` | `left` y `right` (2–20) | `pairs` como biyección que cubre toda la izquierda |
| `ordering` | `items` (2–20) | `order`: permutación exacta de todos los ids |

Ids de 1–32 caracteres y únicos en su lista; textos de 1–500; enunciado de
1–2000; hasta 10 tags únicos de 1–32; puntos > 0 y ≤ 100 con dos decimales;
Bloom entre `remember`, `understand`, `apply`, `analyze`, `evaluate` y `create`;
dificultad 1–5. Los decimales se parsean con `Decimal` y se rechazan NaN,
infinito y formas ambiguas como coma o exponente. La validación ocurre en el
dominio antes de escribir, y un error no deja filas parciales. La materia no
cambia entre versiones: un `subject_id` distinto devuelve `422`.

Las claves y los enunciados no se registran en logs. Con PostgreSQL 17
descartable y `TEST_DATABASE_URL`:
`uv run --locked pytest tests/test_questions_migration.py tests/test_questions_api.py tests/test_question_types.py`.

## Evaluaciones y asignaciones · F2 T2

La revisión `0009_assessments` añade `assessments`, `exam_versions`,
`version_items` y `assignments`. Un examen pertenece a una materia y a un
docente; cada versión congela un snapshot de ítems, blueprint y política de
retroalimentación al publicarse. Publicar no modifica intentos ni versiones
anteriores, y una versión publicada no se puede editar ni borrar por SQL: dos
triggers rechazan `UPDATE`/`DELETE` de la versión y cualquier cambio en sus
ítems. Las claves foráneas compuestas impiden mezclar instituciones.

| Ruta bajo `/api/v1/tenants/{tenant_id}` | Permiso |
|---|---|
| `POST /assessments` | Docente autor. `404 subject_not_found` si la materia es de otra institución. |
| `GET /assessments` | Docente ve las propias; administrador y dirección, todas. Incluye última versión y estado. |
| `POST /assessments/{id}/versions` | Docente propietario; crea el siguiente borrador. Otro docente recibe `404`. |
| `POST /assessments/{id}/versions/{n}/publish` | Docente propietario. Repetir publicación devuelve `409 already_published`. |
| `GET /assessments/{id}/versions/{n}` | Docente propietario, administrador y dirección. Nunca incluye `answer_key`. |
| `POST /assignments` | Docente propietario del grupo y del examen; la versión debe estar publicada. |
| `GET /assignments` | Docente ve los de sus grupos; administrador y dirección, todos. |
| `GET /assignments/{id}` | Mismo alcance que el listado. No existe acceso estudiantil en T2. |

Una versión recibe `items` con al menos un elemento, posiciones únicas y
contiguas desde 0, sin repetir versión de pregunta, y `max_points` con dos
decimales, mayor que 0 y menor o igual a los puntos de la pregunta referenciada.
`blueprint` admite solo `instructions` (1–2000); `feedback_policy` exige
`show_score` booleano y opcionalmente `show_keys` (por defecto `false`). Una
asignación exige `starts_at` con zona horaria, `starts_at < ends_at`, duración
de 60 a 86400 segundos que no exceda la ventana, 1–10 intentos y `policy`
exacta con `order` (`fixed`/`random`) y `feedback` (`score`/`none`). El servidor
genera un código de 8 caracteres `A-Z0-9` único por institución.

Errores: `404` para otra institución, recurso invisible o docente no
propietario; `422` para validación; `409` al republicar. Las escrituras exigen
`Origin` exacto y `X-CSRF-Token`. `points` y `max_points` viajan como cadenas
decimales exactas. Los listados y la vista previa nunca exponen claves de
respuesta. Con PostgreSQL 17 descartable y `TEST_DATABASE_URL`:
`uv run --locked pytest tests/test_assessments_migration.py tests/test_assessments_api.py`.

## Acceso estudiantil e intentos · F2 T3

El estudiante ya puede identificarse con código de asignación, NIE y PIN
individual, iniciar o retomar su intento, guardar respuestas con revisión y
entregar una sola vez. El plazo y la nota pendiente siguen siendo del servidor:
el navegador solo muestra lo que la API confirma.

```sh
# con PostgreSQL 17 descartable y TEST_DATABASE_URL
uv run --locked pytest tests/test_attempts_migration.py tests/test_attempts_api.py
```

### Esquema

La revisión `0010_attempts` añade `enrollment_pins`, `access_sessions`,
`attempts`, `attempt_items`, `answers` e `idempotency_records`. Agrega además
las claves únicas `(tenant_id, id)` que faltaban en `enrollments` y
`assignments` para las claves foráneas compuestas. Guarda solo digests SHA-256
de 32 bytes para PIN y token de sesión, exige `revision >= 1`, `max_points > 0`,
`deadline_at > started_at` y una respuesta JSON de tipo objeto o arreglo. El
descenso elimina solo lo agregado y conserva los datos de `0009_assessments`.

| Tabla | Restricciones clave |
|---|---|
| `enrollment_pins` | Una fila por inscripción; digest único; rotación actualiza `pin_digest` y `rotated_at`. |
| `access_sessions` | Token opaco hasheado, vencimiento y revocación; FK compuesta a asignación, inscripción y estudiante. |
| `attempts` | Único por institución, asignación, estudiante y número; estados `active`, `submitted`, `expired`, `graded`, `under_review`. |
| `attempt_items` | Orden e ítems congelados al iniciar; únicos por posición y por versión de pregunta. |
| `answers` | Una respuesta por ítem de intento; revisión y hora del servidor. |
| `idempotency_records` | Único por institución, alcance y clave; guarda el recibo devuelto. |

### PINs

`POST /api/v1/tenants/{tenant_id}/assignments/{assignment_id}/pins` genera un
PIN aleatorio URL-safe de 12 caracteres para cada inscripción del grupo,
reemplaza los anteriores y los devuelve una sola vez como
`{student_id, external_id, first_name, last_name, pin}`. Solo el docente
propietario del grupo puede llamarlo; administración, dirección y otro docente
reciben `403` o `404`, y otra institución devuelve `404 tenant_not_found`. Exige
`Origin` exacto y `X-CSRF-Token`. El PIN no se registra ni se guarda en claro.

### Rutas del estudiante

| Ruta bajo `/api/v1` | Contrato |
|---|---|
| `POST /student/access` | Público; `{tenant_slug, assignment_code, nie, pin}`. Reemplaza una cookie `__Host-student_session` separada de la de personal y devuelve nombres, asignación, ventana, `csrf_token` y `expires_at`. |
| `POST /student/attempts` | Cookie, `Origin` y CSRF. Inicia o retoma el intento activo; crea uno nuevo si no hay. |
| `GET /student/attempts/{id}` | Cookie. Actualiza último contacto, vence si corresponde y devuelve estado, plazo, ítems y respuestas guardadas. |
| `PUT /student/attempts/{id}/answers/{item_id}` | Cookie, `Origin` y CSRF. Guarda `{response, expected_revision?}` y devuelve `{item_id, revision, server_received_at}`. |
| `POST /student/attempts/{id}/submit` | Cookie, `Origin`, CSRF e `Idempotency-Key` (8–128). Devuelve el recibo. |
| `GET /student/attempts/{id}/receipt` | Cookie. Devuelve el recibo solo si el intento ya se entregó. |

La sesión estudiantil dura 30 minutos; si vence durante un intento, el
estudiante vuelve a entrar con su PIN y retoma el mismo intento mientras la
ventana siga abierta. Ninguna ruta estudiantil acepta la cookie de personal y
ninguna ruta de personal acepta la cookie estudiantil. Las mutaciones exigen
`Origin` exacto y el `X-CSRF-Token` derivado del token de acceso; los `GET` solo
piden la cookie.

### Plazo, guardado y entrega

Al iniciar, el servidor bloquea asignación e inscripción, verifica ventana e
intentos y congela ítems y orden con una semilla propia. El plazo es
`min(inicio + duración × (1 + extra_time_percent/100), ends_at)`, con la
adecuación de la inscripción y sin pasar del cierre. Un reloj de cliente no
extiende el plazo.

Cada respuesta tiene revisión de servidor. `expected_revision` distinto devuelve
`409 revision_conflict` y no sobrescribe nada. La entrega exige
`Idempotency-Key`: la misma clave y solicitud devuelven el mismo recibo; otra
clave sobre un intento ya entregado devuelve `409 submit_conflict`. Un intento
fuera de plazo se marca `expired`, conserva sus respuestas y rechaza la entrega
con `409 attempt_expired`; no se acepta una entrega tardía aunque el cliente
haya guardado respuestas sin conexión.

Errores: `401 invalid_access` es genérico para slug, código, NIE o PIN
inválidos; `403 assignment_closed` para ventana cerrada; `409` para límite de
intentos, intento cerrado, conflicto de revisión, conflicto de entrega o recibo
no disponible; `422` para cuerpo inválido o clave de idempotencia;
`429 access_limited` con `Retry-After` cuando se excede el límite por origen. El
acceso usa la misma tabla y mecanismo del límite de login, con un contador por
origen separado del de personal. Ninguna respuesta estudiantil incluye NIE,
claves de respuesta, puntajes ni datos de otro estudiante.

Limitaciones de este corte: no hay eventos en vivo, panel de supervisión,
comandos ni calificación. `SUP-01`, la nota y la revisión manual son T4.

## Calificación, panel y auditoría · F2 T4

El docente propietario ya puede calificar automáticamente los ocho tipos
objetivos, corregir una nota con revisiones inmutables y distinguir pendiente,
ausente y cero. Administración y dirección pueden consultar el panel, el CSV y
la auditoría sin modificar notas. Ningún endpoint devuelve claves de respuesta.

```sh
# con PostgreSQL 17 descartable y TEST_DATABASE_URL
uv run --locked pytest tests/test_grading_migration.py tests/test_grading_rules.py tests/test_grading_api.py
```

### Esquema

La revisión `0011_grading` añade `earned_points`, `max_points`, `score` y
`graded_at` a `attempts`, la tabla `grade_revisions`, la tabla `audit_events` y
la clave única `(tenant_id, id)` en `answers` que necesita la clave foránea
compuesta. También agrega restricciones de coherencia: puntos no negativos,
máximo positivo, nota entre 0 y 10 y `score = round(10 × earned / max, 1)`
cuando los tres valores existen. Un intento pendiente puede tener totales sin
nota; un intento sin calificar deja las cuatro columnas en `NULL`.

| Tabla | Restricciones clave |
|---|---|
| `grade_revisions` | `source` objetivo/manual; `status` pendiente/confirmado; pendiente sin puntos; confirmado con puntos; `rationale` obligatorio y no vacío en manuales; FK compuesta `(tenant_id, answer_id)`. |
| `audit_events` | `metadata` JSONB de tipo objeto; acción, objetivo y resultado no vacíos; índices por institución/fecha y por objetivo. |
| Triggers | `UPDATE` y `DELETE` sobre `grade_revisions` y `audit_events` fallan con `check_violation`; el historial solo crece. |

El descenso elimina las columnas y tablas nuevas, sus triggers y la clave de
`answers`, y conserva los datos de `0010_attempts`.

### Reglas de nota

| Tipo | Regla F2 |
|---|---|
| `single_choice`, `true_false` | ID canónico o booleano exacto; todo o nada. |
| `multiple_choice` | Igualdad exacta de conjuntos con la clave; todo o nada. |
| `short_answer` | `trim` + NFC; `casefold` salvo `case_sensitive`; solo aliases explícitos, sin regex. |
| `numeric` | `Decimal` con coma, punto o fracción simple y tolerancia absoluta; sin `eval`, exponente, NaN ni infinito; ambigüedad o error = 0. |
| `fill_blank` | Proporción de espacios con alguna respuesta aceptada; cada espacio cuenta una vez. |
| `matching` | Pares correctos / pares de la izquierda; acotado a 1. |
| `ordering` | Posiciones correctas / n; acotado a 1. |

`points = max_points × proporción`, cuantizado a dos decimales con redondeo
mitad hacia arriba y acotado entre 0 y `max_points`. La nota del intento es
`10 × puntos confirmados / máximo aplicable`, cuantizada a un decimal; una
respuesta pendiente deja el intento en `under_review` sin nota, nunca en cero.
Un intento no iniciado es ausente. Los tipos abiertos con rúbrica quedan fuera
de F2.

### Rutas

| Ruta bajo `/api/v1/tenants/{tenant_id}` | Permiso |
|---|---|
| `POST /attempts/{id}/grade` | Docente propietario del grupo y del examen. Califica respuestas existentes con revisiones confirmadas, omite las no respondidas y devuelve totales. Repetir devuelve `409 already_graded`; un intento activo, `409 attempt_not_submitted`. |
| `GET /attempts/{id}/review` | Docente propietario; administración y dirección en lectura. Devuelve ítem, enunciado, máximo, respuesta y última revisión; nunca la clave. |
| `POST /answers/{id}/grade` | Docente propietario. Cuerpo `{status, points?, rationale}`; pendiente exige `points` nulo, confirmado exige puntos entre 0 y el máximo. Crea una revisión manual, recalcula y audita. |
| `GET /assignments/{id}/attempts` | Docente propietario; administración y dirección. Una fila por inscrito con último intento, estado, horas y totales; los pendientes y ausentes no muestran nota. |
| `GET /groups/{id}/grades` | Docente propietario; administración y dirección. CSV `external_id,first,last,status,earned,max,score` de la asignación más reciente del grupo. |
| `GET /audit` | Solo administración y dirección; eventos recientes con metadatos saneados. |

Las escrituras exigen `Origin` exacto y `X-CSRF-Token`. Otra institución en la
ruta devuelve `404 tenant_not_found`; un recurso de otro docente, `404`; el
resto de roles, `403`. La calificación manual materializa primero las
revisiones objetivas de las demás respuestas para que el total sea coherente,
sin sobrescribir revisiones manuales existentes. Todas las validaciones ocurren
antes de escribir: un `422` no deja revisiones ni eventos parciales.

El estado del panel usa `active`, `submitted`, `expired`, `under_review` y
`graded`; los intentos inexistentes aparecen como `absent`. El CSV traduce
`under_review` a `pending`, mantiene `absent` separado y antepone `'` a las
celdas que comienzan con `=`, `+`, `-`, `@` o un carácter de control para
evitar fórmulas. El orden es estable por apellido, nombre, identificador y
`id`.

Cada calificación y revisión manual agrega un evento append-only con actor,
acción, objetivo, resultado, correlación y metadatos sin respuestas ni claves.
Los eventos se consultan solo con rol autorizado. Las limitaciones de este
corte: no hay ponderaciones por período, recuperación ni aprobación de comité;
el CSV usa la asignación más reciente del grupo y no una libreta ponderada; la
revisión manual se rechaza mientras el intento sigue activo.

## Soporte en vivo, incidencias y comandos · F3

F3 agrega supervisión proporcional sin cámara, biometría ni sanciones automáticas. La migración `0012_support` y los nuevos endpoints conservan el contrato de intentos de F2: `GET /student/attempts/{id}` sigue devolviendo exactamente los mismos campos y el estado de soporte se consulta en una ruta aditiva separada.

```sh
# con PostgreSQL 17 descartable y TEST_DATABASE_URL
uv run --locked pytest tests/test_support_migration.py tests/test_support_events.py \
  tests/test_support_commands.py tests/test_support_live.py tests/test_support_ws.py
```

### Esquema

La revisión `0012_support` agrega `attempt_events`, `incidents`, `attempt_messages`, `attempt_commands` y `assignment_sequences`, y añade `paused_at`, `paused_seconds`, `extra_attempts` y `last_sequence` a `attempts`. El descenso elimina solo lo agregado y conserva los datos de `0011_grading`.

| Tabla | Restricciones clave |
|---|---|
| `attempt_events` | Evento técnico crudo; `event_uuid` único por institución e intento; `payload` JSONB objeto; clave foránea compuesta al intento. |
| `incidents` | Una incidencia abierta por `(institución, intento, tipo)` con índice único parcial; `severity` informativa/aviso/alerta; `occurrences >= 1`; resolución coherente con actor, hora y nota. |
| `attempt_messages` | Mensaje de 1–500 caracteres con autor, fecha y acuse opcional; acuse idempotente. |
| `attempt_commands` | Comando aplicado con motivo, actor, resultado e `idempotency_key` única por institución; hash SHA-256 del cuerpo. |
| `assignment_sequences` | Contador por asignación con clave compuesta y clave foránea compuesta; se incrementa con bloqueo de fila por cada evento emitido. |

### Eventos del estudiante

`POST /api/v1/student/attempts/{attempt_id}/events` acepta cookie estudiantil, `Origin` exacto y `X-CSRF-Token`, y solo el intento propio. Recibe de 1 a 50 eventos `{event_id, type, occurred_at, payload?}`. Los tipos válidos son `visibility_hidden`, `visibility_visible`, `fullscreen_exit`, `fullscreen_enter`, `heartbeat_missed`, `network_lost`, `network_restored`, `camera_unavailable`, `permission_denied` y `preflight_failed`; `occurred_at` debe incluir zona horaria y el `payload` no puede superar 2 KB serializados.

La respuesta es `{accepted, duplicates, incidents}`. La deduplicación es por `(institución, intento, event_uuid)`: un reenvío no escribe nada. Las incidencias lógicas se agregan por tipo: `visibility_hidden`/`fullscreen_exit` → `focus_lost`; `heartbeat_missed`/`network_lost` → `connection_lost`; `camera_unavailable`/`permission_denied` → `camera_issue`; `preflight_failed` → `preflight_issue`. Los demás eventos se guardan sin abrir incidencia. Un lote inválido devuelve `422` sin escritura parcial; un intento entregado, vencido o cerrado devuelve `409 attempt_closed`. Ningún evento cambia el estado, pausa, califica ni sanciona.

### Estado de soporte del estudiante

`GET /api/v1/student/attempts/{attempt_id}/support` es una ruta aditiva que devuelve `{attempt_id, status, paused, paused_at, extra_attempts, deadline_at, messages}` con hasta 20 mensajes, del más antiguo al más reciente. Cada mensaje expone `id`, `body`, `created_at` y `acknowledged_at`; nunca incluye respuestas, claves, notas ni NIE. `POST /api/v1/student/attempts/{attempt_id}/messages/{message_id}/ack` acusa recibo con `Origin` y CSRF y devuelve `{message_id, acknowledged_at}`; un mensaje de otro intento devuelve `404`.

Una pausa congela solo el autoguardado: `PUT .../answers/...` responde `409 attempt_paused` y conserva las respuestas ya guardadas. La entrega sigue permitida mientras el intento está pausado y no se pierde ninguna respuesta: al entregar se limpia `paused_at` y el tiempo pausado transcurrido se acumula en `paused_seconds`, de modo que el estado guardado, el panel y la línea de tiempo informan `paused=false`.

### Panel en vivo y línea de tiempo

| Ruta bajo `/api/v1/tenants/{tenant_id}` | Permiso |
|---|---|
| `GET /assignments/{id}/live` | Docente autor de la asignación, administración, dirección y supervisión. Docente no autor recibe `404`; otros roles, `403`. |
| `GET /attempts/{id}/timeline` | Mismo alcance que el panel. |
| `POST /attempts/{id}/commands` | Docente autor, administración y supervisión. Dirección y otros roles reciben `403`; docente no autor, `404`. |
| `POST /incidents/{id}/resolve` | Mismo alcance que los comandos. |

El panel devuelve la asignación y el último intento de cada inscrito con `connection`, `last_seen_at`, `paused`, `deadline_at`, respuestas contestadas/total, incidencias abiertas y mensajes sin acusar. `connection` es `offline` si el último contacto supera 5 minutos, `stale` si supera 90 segundos en un intento activo, y `connected` en otro caso. Incluye `student.external_id` como identificador institucional; no agrega un campo `nie` ni expone PIN, respuestas, claves ni notas.

La línea de tiempo devuelve el intento con `unanswered_items` (ítems sin respuesta, ordenados por posición). Cada ítem expone `item_id`, `position`, `type`, `stem` truncado a 200 caracteres, su `question_version_id` vigente y hasta 20 `replacement_candidates`. Cada candidato es `{question_version_id, question_id, version, stem, type, points}` del mismo tenant y del mismo `type` que el ítem, usando solo la última versión de cada pregunta, excluyendo la versión vigente del ítem, ordenado por `question_id` y `version`, con `stem` truncado a 200 caracteres y `points` con dos decimales; nunca incluye `answer_key`, `body` ni material de clave. La línea también incluye los últimos 200 eventos saneados (`type`, `occurred_at`, `received_at`, `payload`), incidencias, mensajes y comandos con `motive` y `actor_user_id`. Las colecciones están ordenadas por tiempo ascendente.

### Comandos

Cada comando exige `Idempotency-Key` de 8 a 128 caracteres, motivo de 1 a 500 y un `payload` objeto con la forma exacta del tipo. La misma clave con el mismo cuerpo devuelve el resultado guardado; la misma clave con otro cuerpo devuelve `409 command_conflict`. Cada comando aplicado registra un evento append-only en `audit_events` con actor, acción `attempt.<tipo>`, motivo y resultado. Un error `4xx` no deja filas de comando, mensaje ni auditoría.

| Comando | Efecto |
|---|---|
| `pause` | Solo en intento activo y no pausado; fija `paused_at`. |
| `resume` | Solo en intento activo y pausado; si el intento no está activo devuelve `409 attempt_not_active`; si no está pausado, `409 invalid_command_state`. Suma el tiempo transcurrido a `paused_seconds` y al plazo, y limpia `paused_at`. |
| `message` | `{body}` de 1–500; crea el mensaje y devuelve `{message_id}`. |
| `extend` | `{seconds}` de 60–3600; solo en intento activo; desplaza el plazo. |
| `new_attempt` | Incrementa `extra_attempts`; el límite de inicio considera la suma de intentos extra del estudiante. |
| `replace_item` | `{item_id, question_version_id}`; solo antes de responder y en intento activo. Exige el mismo `type` (`422 question_type_mismatch`), conserva la posición y toma `max_points` de la versión nueva. Si el ítem ya tiene respuesta devuelve `409 item_answered`. |

La resolución de una incidencia exige nota de 1–500, fija `state='resolved'`, actor, hora y nota, audita `incident.resolve` y emite el evento correspondiente. Repetirla devuelve `409 incident_already_resolved` sin escribir.

### WebSocket

`WS /ws/v1/assignments/{assignment_id}` autentica con la cookie de personal y autoriza como el panel en vivo. Al conectar envía `{event_id, type: "snapshot", sequence, occurred_at, payload}`; luego emite `attempt_updated`, `incident_open`, `incident_resolved`, `message` y `command`. La secuencia es monótona por asignación y se persiste en `assignment_sequences` con bloqueo de fila dentro de la misma transacción que muta el estado; `attempts.last_sequence` refleja el último valor emitido para el intento. El servidor revalida sesión y membresía antes de cada emisión.

Códigos de cierre: `4401` sin sesión, `4403` sin autorización, `4404` asignación desconocida y `4408` sesión o membresía revocada. El hub es en proceso: un reinicio, un salto de secuencia o un despliegue con más de una réplica obligan al cliente a reconstruir el estado por REST. La difusión entre instancias queda fuera de F3 hasta introducir Redis. `{"type": "ping"}` devuelve `{"type": "pong", "sequence"}`.

### Límites de F3

No hay cámara, video, capturas, grabación, biometría ni inferencia de atención. Las señales son técnicas e inciertas y no sancionan. La supervisión tiene alcance de institución en F3 (sin filtro por grupo asignado). El panel, la línea de tiempo y los comandos son solo de personal autenticado; ninguna respuesta o clave se transmite por WebSocket.

## Probar F1 con datos sintéticos

Usá una base descartable, nunca una con datos reales. Después de
`alembic upgrade head`, desde `backend/`:

```sh
SEED_DEMO=1 DATABASE_URL='postgresql+psycopg://…' \
  uv run --locked python scripts/seed_demo.py
```

El script imprime una contraseña aleatoria, los dos IDs de institución y los
usuarios `admin@demo.test`, `docente@demo.test`, `direccion@demo.test` y
`admin.sur@demo.test`. Crea dos instituciones aisladas, materia, grupo,
estudiantes con NIE `00123`/`00124`, adecuaciones y un currículo de ejemplo.
No crea datos reales ni se ejecuta sin `SEED_DEMO=1`.

Con `uv run --locked uvicorn app.main:app --host 127.0.0.1` podés abrir
`http://127.0.0.1:8000/docs`, iniciar sesión con el ID de institución y probar
las rutas. La interfaz web de F1 todavía no existe; esta es una vista de API.

## Probar F2 con el seed sintético

El mismo seed agrega un examen publicado, una asignación abierta y un intento
entregado, para recorrer autoría, entrega y calificación sin datos reales.
Después de `alembic upgrade head`, desde `backend/`:

```sh
SEED_DEMO=1 DATABASE_URL='postgresql+psycopg://…' \
  uv run --locked python scripts/seed_demo.py
```

El bloque F2 usa a `docente@demo.test` como autor y deja:

| Dato | Valor fijo |
|---|---|
| Examen | `Diagnóstico sintético F2`, versión 1 publicada, 8 ítems congelados (uno por tipo objetivo), 12.00 puntos |
| Asignación | grupo Norte, código `F2DEMO26`, ventana de 6 h abierta al sembrar, 3600 s, 2 intentos, orden fijo y feedback de nota |
| PIN de `00123` Ana Lopez | `DemoAna2026x` |
| PIN de `00124` Luis Perez | `DemoLuis2026` |
| Intento de Luis | ya `submitted`, con 8 respuestas y sin calificar; la calificación objetiva da 6.3 |

Solo se guardan los digests de los PIN; el seed imprime los PIN en claro una
vez. Reejecutarlo no duplica filas ni rota PINs, código, ventana o intento, así
que el mismo comando sirve para volver al estado de demo.

Flujo esperado: el docente califica el intento de Luis con
`POST /api/v1/tenants/{tenant_id}/attempts/{id}/grade` y lo revisa en el panel,
el CSV y la auditoría; Ana inicia el suyo con el código y su PIN desde el portal
estudiantil, por lo que el panel la muestra como `absent` hasta que entrega.
Ningún endpoint devuelve claves de respuesta.

Verificación con PostgreSQL 17 descartable y `TEST_DATABASE_URL`:
`uv run --locked pytest tests/test_seed_demo.py` migra un esquema nuevo, corre
el seed dos veces y comprueba conteos, PINs, ventana, intento e idempotencia.

## IA adaptativa y biblioteca curada · F4

La revisión `0013_ai_library` añade `ai_jobs`, `ai_candidates`,
`library_items` y `ai_quota_usage`. La IA es opcional: por defecto el
proveedor está deshabilitado y ningún flujo de rendir, entregar o calificar
depende de ella.

### Proveedor y configuración

`AIProvider` expone `generate_items` y `suggest_grade`. En F4 existen solo dos
adaptadores locales: `disabled` (por defecto) y `synthetic` (determinista, sin
red). Un proveedor real es un adaptador de servidor y configuración, nunca un
cambio de contrato; las claves viven solo en el backend y no se guardan,
devuelven ni registran. Variables de entorno:

| Variable | Valor por defecto | Efecto |
|---|---|---|
| `AI_PROVIDER` | `disabled` | Proveedor del despliegue; cada institución puede heredarlo o elegir otro. `disabled` falla con `provider_disabled`; `synthetic` genera salida local; cualquier otro valor se trata como deshabilitado. |
| `AI_JOB_TIMEOUT_SECONDS` | `5` | Presupuesto de reloj para el proveedor; al excederse el job falla con `timeout`. |
| `AI_DAILY_JOB_QUOTA` | `50` | Cupo diario del despliegue por institución y día UTC; una institución puede heredarlo o fijar el suyo. Al agotarse responde `429 ai_quota_exceeded` con `Retry-After`. |

El trabajo se ejecuta dentro de la petición y siempre persiste
`queued → running → succeeded|failed|cancelled`, con intentos, latencia y un
resumen saneado de la solicitud. La cola real con worker llega en F7.

### Configuración por institución

La revisión `0016_ai_settings` añade `ai_settings`, con dos preferencias por
institución: el proveedor (`disabled` o `synthetic`; `null` hereda) y el cupo
diario (`null` hereda, rango 0–10000). La tabla no tiene columnas para claves,
tokens, modelos ni prompts. Habilitar un proveedor con credenciales reales
sigue siendo un paso de operación en el backend con su propia autorización; la
pantalla lo explica pero no lo pide.

| Ruta bajo `/api/v1/tenants/{tenant_id}` | Permiso |
|---|---|
| `GET /ai/settings` | Administración. Devuelve la elección, el valor del despliegue, el efectivo, el uso de hoy en UTC, si se alcanzó el límite y el timeout. |
| `PUT /ai/settings` | Administración; `Origin` y CSRF. Cuerpo `{"provider": "inherit"\|"disabled"\|"synthetic", "daily_job_quota": 0..10000\|null}`. Registra la auditoría `ai.settings` con el actor y los valores nuevos. |

`GET` y `PUT` devuelven la misma forma después de guardar: `provider`,
`effective_provider`, `deployment_provider`, `daily_job_quota`,
`effective_quota`, `deployment_quota`, `used_today`, `limit_reached` y
`timeout_seconds`. Nunca incluye claves, tokens, nombres de modelo ni prompts.

Precedencia: el proveedor efectivo es el de la institución cuando está fijado y
si no `AI_PROVIDER`; `disabled` siempre gana sobre un despliegue `synthetic`.
El cupo efectivo es el de la institución cuando está fijado y si no
`AI_DAILY_JOB_QUOTA`; un cupo de 0 bloquea todos los jobs con
`429 ai_quota_exceeded` sin consumir cuota. Cada job usa el adaptador de su
institución, cacheado por nombre en el proceso. Otros roles reciben
`403 permission_denied`, otra institución `404 tenant_not_found` y un valor
inválido `422 invalid_request` sin escribir ni auditar nada.

### Jobs

| Ruta bajo `/api/v1/tenants/{tenant_id}` | Permiso |
|---|---|
| `POST /ai/jobs` | Docente; `Origin` y CSRF. Devuelve `202` con `id`, `kind`, `status` y `created_at`. |
| `GET /ai/jobs` | Docente ve los propios; administrador y dirección, todos. Últimos 50, más nuevos primero; filtros `kind`, `status`, `limit`. |
| `GET /ai/jobs/{id}` | Mismo alcance. Docente propietario recibe `request`; administrador y dirección nunca reciben la solicitud ni la respuesta del estudiante. |
| `POST /ai/jobs/{id}/cancel` | Docente propietario; `409 job_finished` si ya terminó. |

Cuerpos: `{"kind": "generate_items", "request": {...}}` o
`{"kind": "suggest_grade", "request": {"stem", "criteria": [{"criterion_id",
"description", "max_points"}], "answer"}}`. La generación acepta `topic`
(obligatorio), `instructions`, `objective` e `indicator` (opcionales, 1–300
caracteres cuando se envían), `level`, `subject`, `subject_id`, `bloom`,
`difficulty`, `count` (1–10), `types`, `language` y `points`; un campo extra o
un texto fuera de límite devuelve `422 invalid_request` sin crear job ni
consumir cuota. Los textos se tratan como datos: se eliminan caracteres de
control, se recortan espacios y nunca se interpretan como instrucciones.
Tampoco se guardan claves, tokens ni datos personales.

`objective` e `indicator` son referencias curriculares opcionales: se guardan
saneadas en la solicitud, se pasan al proveedor y el proveedor sintético puede
citarlas en el enunciado. A diferencia de `topic` e `instructions`, un carácter
de control, un valor que no sea texto o más de 300 caracteres en ellos se
rechaza con `422 invalid_request` en vez de limpiarse. La API nunca afirma
alineación curricular: solo la registra cuando el docente envía el objetivo o
el indicador; sin esa fuente no la inventa.

Códigos de error persistidos: `provider_disabled`, `timeout`, `invalid_output`
(la generación no pasó el validador de preguntas), `invalid_suggestion` (rúbrica
inválida) e `invalid_request`. Una salida inválida no crea candidatos.

### Candidatos

| Ruta bajo `/api/v1/tenants/{tenant_id}` | Permiso |
|---|---|
| `GET /ai/jobs/{id}/candidates` | Docente propietario recibe `payload` con `answer_key`; administrador y dirección, el mismo `payload` sin `answer_key`. |
| `PATCH /ai/candidates/{id}` | Docente propietario, solo en `proposed`; revalida y marca `edited`. |
| `POST /ai/candidates/{id}/accept` | Docente propietario. Crea una pregunta y su versión 1 con el docente como autor, en una sola transacción, y deja auditoría. |
| `POST /ai/candidates/{id}/reject` | Docente propietario; `rationale` de 1–500. |

Aceptar con `{"payload": ...}` usa el contenido editado; sin cuerpo usa el
candidato guardado. La materia sale de `subject_id` del job o del cuerpo de
aceptación. Un `payload` inválido devuelve `422 invalid_question` sin escribir
pregunta, versión ni auditoría. Un `rationale` vacío o solo con espacios
devuelve `422 invalid_request` y el candidato sigue en `proposed`. Un candidato
ya decidido devuelve `409 candidate_decided`. Aceptar nunca publica un examen:
solo agrega una versión normal al banco.

### Sugerencia de rúbrica (T06)

El resultado es `{"criteria": [{"criterion_id", "points", "justification",
"uncertainty"}], "total_points", "total_max"}`, con puntos en cadena de dos
decimales. El servidor recalcula los totales y falla el job con
`invalid_suggestion` si un criterio supera su máximo, si falta un criterio o su
justificación, si aparece un `criterion_id` desconocido o duplicado, si la
incertidumbre no es `low|medium|high`, o si un total reportado supera el total
de la rúbrica. Ningún job escribe `grade_revisions`: la nota final siempre la
aplica el docente con `POST /answers/{id}/grade`.

### Biblioteca curada

Estados `draft → in_review → approved | rejected`. El autor edita su borrador y
lo envía; solo curaduría aprueba o rechaza (rechazar exige nota). Aprobar o
rechazar registra revisor y auditoría; una transición inválida devuelve
`409 invalid_transition`.

| Ruta bajo `/api/v1/tenants/{tenant_id}` | Permiso |
|---|---|
| `POST /library` | Docente; valida con el validador de preguntas y crea un `draft`. |
| `PATCH /library/{id}` | Autor o curador, solo en `draft`; cuerpo parcial, revalidado completo. |
| `POST /library/{id}/submit` | Autor o curador; pasa a `in_review`. |
| `POST /library/{id}/approve` | Solo curador; nota opcional. |
| `POST /library/{id}/reject` | Solo curador; `note` obligatoria de 1–500. |
| `GET /library` | Personal: ítems aprobados para todos; autor y curaduría ven además sus borradores. Filtros `subject_id` y `status`. |
| `POST /library/{id}/import-into-bank` | Docente; solo ítems aprobados. Crea la pregunta y versión con la materia del ítem y atribución. |

`answer_key` se omite de toda proyección que no sea el autor o curaduría.
Importar agrega la etiqueta `biblioteca` cuando hay espacio y guarda
`library_item_id`, `source` y `license` en el metadato de auditoría. Otra
institución devuelve `404`; supervisión y comité solo leen ítems aprobados sin
claves; estudiantes no tienen acceso a la biblioteca.

Limitaciones de F4: el proveedor real, la cola con worker, reintentos acotados y
el cortacircuitos quedan para fases posteriores; el timeout se aplica por
petición. No se usa IA para integridad, sanciones ni rasgos personales.

Con PostgreSQL 17 descartable y `TEST_DATABASE_URL`:
`uv run --locked pytest tests/test_ai_migration.py tests/test_ai_jobs.py tests/test_ai_candidates.py tests/test_ai_grading.py tests/test_ai_injection.py tests/test_library_api.py`.

## Papel, QR y digitación por versión · F5 en desarrollo

La revisión `0014_hybrid` agrega `print_variants`, `print_variant_items`,
`paper_sheets` y `paper_entries` sin modificar las tablas anteriores. Una
versión de impresión es un **mapeo congelado** del orden de ítems y del orden
de opciones derivado de una semilla determinista por institución, versión del
examen y etiqueta. Repetir la creación de una etiqueta devuelve la misma versión
sin tocar la versión publicada del examen.

La generación de QR usa `qrcode==8.2` con su fábrica SVG; no se instala Pillow
ni ninguna librería de imágenes. El QR es una ayuda de búsqueda, no una
credencial: la digitación exige sesión de personal y validación en el servidor.

| Ruta bajo `/api/v1/tenants/{tenant_id}` | Permiso |
|---|---|
| `POST /assignments/{assignment_id}/variants` | Docente propietario; `{"labels": ["A","B"]}`, 1–4 etiquetas únicas de una a ocho letras mayúsculas. |
| `GET /assignments/{assignment_id}/variants` | Docente propietario, administración y dirección; `id`, `label`, `item_count`, `created_at`. |
| `GET /assignments/{assignment_id}/variants/{variant_id}` | Docente propietario, administración y dirección; mapeo congelado con `item_id`, `position`, `question_version_id`, `type`, `max_points` y `option_order`. |
| `GET /assignments/{assignment_id}/print/{variant_id}` | Docente propietario, administración y dirección; HTML listo para imprimir con CSS `@page`, preguntas en el orden de la versión y una hoja de respuestas por código. Cada tipo conserva su cuerpo: opciones, columnas de relación, ítems para ordenar, líneas por espacio en blanco y líneas de respuesta. |
| `POST /assignments/{assignment_id}/sheets` | Docente propietario; `{"variant_id", "student_id"?}`; crea una hoja con código de 10 caracteres sin letras ni dígitos ambiguos. Sin estudiante, la hoja queda imprimible pero no puede digitarse hasta asignarla. |
| `POST /assignments/{assignment_id}/sheets/generate` | Docente propietario; una hoja por estudiante inscrito en el grupo, sin duplicados. |
| `GET /assignments/{assignment_id}/sheets` | Docente propietario, administración y dirección; código, versión, estudiante y estado del intento. `attempt_status` es `unassigned`, `absent` o el estado real del intento. |
| `GET /paper/sheets/{code}` | Docente propietario, administración y dirección; hoja, versión, estudiante, intento y `attempt_status`. |
| `POST /paper/sheets/{sheet_id}/assign` | Docente propietario; `{"student_id"}` inscribe o reasigna un estudiante del grupo antes de la primera digitación; después devuelve `409 sheet_already_entered`. Registra `paper.assign`. |
| `POST /paper/sheets/{code}/entries` | Docente propietario; requiere `Idempotency-Key` y cuerpo `{"answers": [{"item_id", "response"}]}`. |

### Digitación en papel (T10)

La digitación en papel es una acción de personal fuera de la ventana en línea:
no se exige que la asignación esté abierta ni se aplica `max_attempts` al
intento creado por el operador. La primera digitación crea el intento en papel
con el mapeo de la versión: ítems en el orden congelado, `attempt_no` siguiente,
estado `submitted`, `submitted_at` y `last_seen_at` en el momento de la entrada.
Cada respuesta se guarda con revisión 1 y se califica con el mismo dominio
objetivo del flujo digital; los totales se recalculan con `recompute_attempt`,
sin una segunda regla de nota.

La clave de idempotencia se limita a la hoja: la unicidad es
`(institución, hoja, clave)` y el hash incluye el identificador de la hoja, así
que la misma clave en otra hoja es una entrada nueva. Repetir la misma clave con
el mismo cuerpo devuelve exactamente el mismo resultado sin crear filas. La
misma clave con otro cuerpo devuelve `409 entry_conflict`. Un ítem ajeno a la
versión, un ítem duplicado o una respuesta que no es objeto/arreglo devuelve
`422 invalid_entry` sin escritura parcial. Una corrección con otra clave solo
incrementa la revisión y agrega una revisión de nota objetiva para las
respuestas que realmente cambiaron; las respuestas y revisiones anteriores
quedan intactas. Cada entrada registra un único `paper.entry` en auditoría con
código de hoja, actor, cantidad de ítems y resultado.

La hoja impresa no lleva NIE, nombres ni datos personales: el código identifica
la hoja y el estudiante se asocia en el sistema o con `POST .../assign`. Ninguna
respuesta de hojas, versiones o impresión incluye claves de respuesta.

Con PostgreSQL 17 descartable y `TEST_DATABASE_URL`:
`uv run --locked pytest tests/test_hybrid_migration.py tests/test_hybrid_variants.py tests/test_hybrid_print.py tests/test_hybrid_paper.py tests/test_hybrid_equivalence.py`.

## Libro de notas, analítica y repaso · F6

La revisión `0015_analytics` agrega `grading_policies`, `gradebook_entries` y
`review_drafts` sin modificar tablas anteriores. Las políticas son versionadas
por institución y período; publicar congela la fila y el índice parcial permite
una sola política publicada por período. Los pesos se guardan como arreglo
`{category, weight}` y PostgreSQL rechaza una política publicada cuyos pesos no
sumen 100. Las entradas referencian estudiante, política, asignación e intento
con claves foráneas compuestas por institución; una recuperación debe referenciar
una entrada original. El `downgrade` elimina solo lo agregado por F6.

### Analítica (ANA-01, T11)

`GET /api/v1/tenants/{tenant_id}/assignments/{assignment_id}/analytics`
acepta `policy=last|best|selected` (por defecto `last`) y, solo con `selected`,
`attempt_id`. Docente propietario del grupo, administración, dirección y
supervisión pueden leer; otro docente recibe `404` y otra institución `404`.
El intento oficial se elige entre intentos `graded` de la versión publicada
actual de la asignación: `last` el más reciente, `best` el de mayor nota y
`selected` el intento explícito. Los intentos de otra versión, pendientes o sin
calificar no entran y se informan como faltantes. La respuesta nunca incluye
claves de respuesta, NIE ni identidad de estudiantes; solo números agregados e
identificadores de ítem (`version_items.id`).

Indicadores por ítem: `correct_rate` (solo tipos dicotómicos), `partial_rate`
(puntos/máximos sobre respondidas), `difficulty` (proporción de logro; menor es
más difícil), `answered`, `distractors` (solo selección simple y múltiple; en
múltiple la suma de porcentajes puede superar 1), `discrimination` y `flags`
(`hard` si la proporción de logro es menor o igual que 0.35; `review` si la
discriminación es negativa). Con `selected`, la muestra es el intento indicado y
`missing` es 0. La discriminación es la correlación ítem-total
corregida y solo se calcula con `n >= 10`, al menos dos ítems y varianza del
ítem y del resto mayores que cero. `reliability` calcula alfa de Cronbach sobre
la matriz completa de intentos con todos los ítems respondidos, solo con
`K >= 2`, `n >= 20` y varianza total mayor que cero. Cuando una guarda no se
cumple, el valor es `null` y `reason` es `insufficient_n`, `no_variance` o
`insufficient_items`; el cliente debe mostrar "no calculable" y nunca presentar
alfa como prueba de validez.

### Libro y políticas

| Ruta bajo `/api/v1/tenants/{tenant_id}` | Permiso |
|---|---|
| `POST /gradebook/policies` | Administrador; `{period_label, weights, absent_as_zero, recovery_precedence}`; crea un borrador con `version` siguiente y exige pesos que sumen 100. |
| `PATCH /gradebook/policies/{id}` | Administrador y solo mientras sea borrador; `409 policy_published` después de publicar. |
| `POST /gradebook/policies/{id}/publish` | Administrador; congela la política. Un período ya publicado devuelve `409 policy_published`. |
| `GET /gradebook/policies?period=` | Cualquier miembro con sesión vigente. |
| `POST /gradebook/entries` | Docente sobre estudiantes de sus grupos (o del grupo de la asignación) y administrador. |
| `GET /gradebook?period=&student=&group=` | Administración, dirección, supervisión y docente; el docente solo ve sus grupos. |
| `GET /gradebook/export?period=&group=` | Mismo alcance; CSV con `Content-Disposition: attachment`. |

Una entrada admite `evaluation`, `manual` o `recovery` y estado `absent`,
`pending` o `confirmed`. Solo `confirmed` lleva puntos; `pending` y `absent`
conservan `points: null` y nunca se convierten en cero salvo que la política
publicada tenga `absent_as_zero`. Un `recovery` debe indicar `supersedes_id` de
una entrada del mismo estudiante y período; con precedencia `original` se
ignora para el cálculo, con precedencia `recovery` reemplaza a la original en
el cálculo y ambas filas quedan almacenadas. Cada escritura de entrada registra
`gradebook.entry.create` con actor, estado, fuente y puntos; las políticas
registran `gradebook.policy.create`, `.update` y `.publish`.

`GET /gradebook` devuelve `{period, policy, entries, totals}`. Cada total por
estudiante incluye `weighted` (solo entradas confirmadas, categoría ponderada y
escala 0–10), `final` (`null` si hay pendientes o ausentes sin regla de cero),
las listas `pending` y `absent`, y el conteo `confirmed`. El fixture numérico
8×0.4 + 7×0.6 devuelve `"7.40"`. La exportación ordena de forma estable por
apellido, nombre, NIE, categoría y etiqueta, y aplica protección de fórmulas a
todas las celdas.

### Repaso de ítems difíciles (ANA-02)

`POST /assignments/{assignment_id}/review-draft` (docente propietario) recibe
`{item_ids}` con identificadores de la versión publicada actual, valida la
selección y crea una **evaluación borrador nueva** del mismo tipo de materia que
referencia las mismas versiones de pregunta con sus máximos. Devuelve
`{draft_id, review_draft_id, item_count, item_ids}`, donde `item_ids` son los
identificadores de la versión fuente realmente referenciados, en el orden de
posición del examen. No copia claves y no publica nada.

La identidad del borrador es la selección normalizada: `review_drafts` guarda
un `selection_hash` SHA-256 determinista y la unicidad es `(institución,
asignación, selection_hash)`. La misma selección, en cualquier orden, es
idempotente y devuelve el mismo borrador; una selección distinta crea otra
evaluación borrador y otra fila, y el borrador anterior conserva su selección.
Una selección inválida se rechaza con `422` aunque ya exista un borrador para la
asignación. Administración recibe `403`; otro docente `404`.

Con PostgreSQL 17 descartable y `TEST_DATABASE_URL`:
`uv run --locked pytest tests/test_analytics_migration.py tests/test_analytics_api.py tests/test_analytics_guards.py tests/test_gradebook_api.py tests/test_review_draft.py`.

## Observabilidad, Classroom y operaciones · F7 en desarrollo

F7 prepara la operación sin prometer producción: salud y métricas acotadas,
registros con `request_id`, un adaptador de Classroom deshabilitado por defecto,
una sonda de carga reproducible y respaldo con restauración verificada. Ver
[ADR 0017](../docs/adr/0017-production-pwa-observability.md).

### Salud, métricas y registros (S4)

`GET /health` sigue siendo liveness sin dependencias. `GET /ready` ejecuta
`SELECT 1` contra PostgreSQL: devuelve 200
`{"status":"ready","checks":{"database":"ok"}}` o 503
`{"status":"not_ready","checks":{"database":"unavailable"}}` sin publicar el
error del driver ni la URL. Si la base no está configurada, `/ready` responde
503. El motor configurado por `DATABASE_URL` usa `connect_timeout=5`, así la
sonda falla en segundos en lugar de quedarse colgada.

`GET /metrics` responde formato Prometheus (`text/plain; version=0.0.4`) sin
dependencias nuevas:

| Métrica | Tipo | Etiquetas |
|---|---|---|
| `http_requests_total` | counter | `method`, `status` |
| `http_request_duration_seconds_sum` / `_count` | summary | `method`, `status_class` |
| `websocket_connections` | gauge | — |
| `ai_jobs_failed_total` | counter | — |
| `support_incidents_open` | gauge | — |

Las etiquetas nunca incluyen ruta, institución, usuario, NIE ni cadena de
consulta: la sonda no etiqueta rutas en absoluto. Los métodos desconocidos se
agrupan en `OTHER` y hay un tope de 200 series; lo que lo excede se pliega en
`{method="OTHER",status="other"}`, así la cardinalidad no crece con el tráfico.
`ai_jobs_failed_total` y `support_incidents_open` se leen de la base; si la base
no responde, esas dos series se omiten en lugar de publicar un cero falso.
`/metrics` no lleva autenticación por diseño de recolección interna: exponelo
sólo en la red del recolector, nunca en el proxy público.

Cada solicitud escribe **una** línea JSON en stdout con exactamente
`request_id`, `method`, `path`, `status` y `duration_ms`. `X-Request-ID` se
acepta sólo si es un UUID; si falta o es inválido se genera uno y se devuelve en
la cabecera `X-Request-ID`. La ruta se normaliza (UUID, hexadecimal largo y
segmentos numéricos pasan a `{id}`) y la cadena de consulta se descarta. No se
registran cuerpos, cookies, tokens, PIN ni cabeceras. Arrancá uvicorn con
`--no-access-log` para no duplicar la línea con el log plano de uvicorn.

Con PostgreSQL 17 descartable y `TEST_DATABASE_URL`:
`uv run --locked pytest tests/test_observability.py`.

### Classroom (INT-01, T12)

El adaptador se entrega **deshabilitado**. `CLASSROOM_PROVIDER` sólo puede
seleccionar `disabled` (predeterminado) o `synthetic`; cualquier otro valor cae
en `disabled`, así una errata nunca habilita una integración remota. `synthetic`
es un proveedor local determinista: valida cursos, simula la vista previa y no
contacta la red. No hay credenciales OAuth en el repositorio, el código no las
lee, guarda ni registra, y los nombres de entorno del futuro piloto quedan
vacíos en [`.env.example`](.env.example). Publicar en Classroom real sigue
pendiente de autorización institucional y de un proyecto OAuth aprobado; F7 no
lo simula.

| Ruta bajo `/api/v1/tenants/{tenant_id}/classroom` | Quién | Contrato |
|---|---|---|
| `GET /status` | administración | `{configured, provider, reason}`; docente recibe 403 |
| `POST /publish` | docente propietario o administración | `{assignment_id, course_id, task_id?}`; devuelve una **vista previa** y nunca publica |
| `POST /publish/{job_id}/confirm` | mismo actor que la vista previa | aplica la publicación una sola vez |
| `POST /grades` | docente propietario o administración | notas borrador; exige `confirm: true` |

La vista previa vive en el proceso (como el hub de soporte): dura 900 s, se
consume en el `confirm` y no sobrevive un reinicio ni se comparte entre workers.
El `confirm` repetido devuelve 404 `preview_not_found`.

Errores estables: 409 `provider_disabled` y 409 `task_not_owned` con
`alternative: "manual_export"` y mensaje en español; 404 `course_not_found`,
404 `preview_not_found`, 404 `assignment_not_found`, 404 `tenant_not_found`;
409 `confirmation_required`; 422 `invalid_grades`; 403 `permission_denied` e
`invalid_csrf`. Los docentes sólo operan asignaciones de sus propios grupos.

**T12.** Si `task_id` pertenece a otro proyecto OAuth —o no existe en el
proyecto configurado— la API responde 409 `task_not_owned` con
`alternative: "manual_export"` y **no** intenta leer, modificar ni publicar esa
tarea; la prueba lo verifica contra el proveedor sintético.

Con PostgreSQL 17 descartable y `TEST_DATABASE_URL`:
`uv run --locked pytest tests/test_classroom_api.py`.

### Sonda de carga (S5)

`scripts/load_test.py` crea estudiantes sintéticos por la API pública y mide el
flujo acceso → intento → autoguardado → entrega. Sólo usa `asyncio` y `httpx`
(dependencias de desarrollo ya presentes). Rechaza `APP_ENV=production`, hosts
que parezcan producción y hosts no locales sin `--allow-nonlocal`; nunca toca
datos reales.

```sh
export LOAD_TEST_STAFF_PASSWORD='<contraseña sintética impresa por seed_demo.py>'
uv run --locked python scripts/load_test.py \
  --base-url http://127.0.0.1:8000 --origin http://127.0.0.1:8000 \
  --tenant-slug demo-north \
  --staff-tenant-id 00000000-0000-4000-8000-000000000001 \
  --assignment-code F2DEMO26 --staff-email docente@demo.test \
  --students 50 --concurrency 10
```

La contraseña va por entorno para no quedar en el historial ni en `ps`. El
acceso estudiantil tiene límite de diez intentos por minuto y por origen: la
sonda adquiere las sesiones respetando `Retry-After` (ese tiempo se informa en
`access_seconds`) y mide sólo el flujo de intento, autoguardado y entrega. La
salida JSON incluye p50/p95/p99 en milisegundos, tasa de error, throughput y
duración.

Resultados reales de una corrida local (PostgreSQL 17.11 en contenedor,
uvicorn 0.54.0 de un solo worker en `127.0.0.1`, datos sintéticos de
`seed_demo.py`, 29 de noviembre de 2026, 50 estudiantes, concurrencia 10):

- Flujo medido: 954 solicitudes, **0 errores**, 12,47 s, 76,5 req/s.
- Latencia por solicitud: p50 112 ms, p95 272 ms, p99 396 ms (máx 618 ms).
- Flujo completo por estudiante: p50 2364 ms, p95 3133 ms, p99 3787 ms.
- La adquisición de sesiones tardó 241,5 s porque el acceso está limitado a diez
  intentos por minuto y por origen (cuatro 429 reintentados); la corrida
  completa duró 254,8 s.

Una corrida anterior, descartada, midió 63 % de error: la sonda reutilizaba una
sola revisión para todos los ítems y la API respondía 409 `revision_conflict`
con razón. Corregida la sonda (revisión por ítem), la corrida reportada arriba
es la que vale; el fallo era de la sonda, no de la API.

Son números locales, no una promesa de capacidad: 100 y 350 usuarios exigen un
staging autorizado y su propia medición con el mismo comando
(`--students 100`, `--students 350`) antes de cualquier afirmación.

### Respaldo y restauración (S6)

```sh
# Respaldo (formato custom, archivo con fecha y sha256)
DATABASE_URL=postgresql+psycopg://usuario:clave@host:5432/assessment \
  ./scripts/backup.sh --output-dir backups

# Restauración en una base con nombre explícito
DATABASE_URL=postgresql+psycopg://usuario:clave@host:5432/assessment \
  ./scripts/restore.sh --target-db assessment_restore \
  --dump backups/assessment-20261129T090558Z.dump
```

`backup.sh` exige `DATABASE_URL`, usa `pg_dump --format=custom` y escribe
`backups/assessment-<UTC>.dump` con permisos `0600`, más su tamaño y `sha256`.
El archivo **no** se cifra: el operador lo cifra antes de sacarlo del host.

`restore.sh` exige `DATABASE_URL` (la base de origen), `--target-db` y `--dump`;
se niega si el destino es la base de origen, si el destino ya existe sin
`--recreate` explícito o si el nombre no cumple `^[a-z][a-z0-9_]{0,62}$`. Crea
la base destino, restaura con `--exit-on-error --single-transaction` y al final
imprime el conteo de filas por tabla.

Runbook de recuperación: (1) preservar la cola de respuestas y el contenedor
caído, sin reiniciar la base; (2) informar a las instituciones afectadas;
(3) suspender nuevas sesiones mientras la base no esté disponible; (4) restaurar
en una base aislada y comparar conteos y hashes de `tenants`, `attempts` y
`gradebook_entries` antes de promover; (5) reconciliar sesiones e intentos
abiertos, y no penalizar entregas afectadas; (6) recién entonces reabrir.

Round trip verificado en local con PostgreSQL 17 descartable: migración + semilla
sintética, `backup.sh`, `restore.sh` a una base nueva, 45 de 45 tablas con el
mismo conteo y hashes idénticos de `tenants` (`c5d0e473…`), `attempts`
(`47d404df…`) y `gradebook_entries` (`b61272f8…`).

## Endurecimiento de producción · T1

La API se prepara para correr detrás del proxy del operador sin cambiar su
contrato. Ver [ADR 0018](../docs/adr/0018-production-config.md).

### Cliente real detrás del proxy (S3)

En Compose el par directo de toda solicitud es el contenedor nginx, así que un
límite calculado con `request.client.host` daría una sola cubeta para todos los
usuarios. `TRUSTED_PROXY_IPS` enumera, separados por coma, las direcciones
IPv4/IPv6 exactas de los proxies propios (sin CIDR; una entrada inválida se
ignora):

```sh
TRUSTED_PROXY_IPS=10.0.0.9,2001:db8::9
```

Sólo si el par directo está en esa lista se toma el primer salto de
`X-Forwarded-For` (recortado y validado como IP). Sin la variable, o si el
encabezado falta, es inválido o viene de otro par, se conserva el par del
socket: un cliente cualquiera no puede inventar cubetas nuevas. El límite de
login de personal y el de acceso estudiantil usan esta dirección; la resolución
nunca lanza y cae al par del socket ante cualquier valor dudoso. La misma regla
gobierna `X-Forwarded-Proto`.

Prueba: `uv run --locked pytest tests/test_client_ip.py` (los casos de cubetas
separadas y de encabezado ignorado requieren `TEST_DATABASE_URL`).

### Arranque seguro (S4)

Con `APP_ENV=production` (o `prod`), `create_app()` recolecta **todos** los
problemas y falla con un único `RuntimeError` en lugar de servir:

- `AUTH_ORIGIN` obligatorio y con `https://` (las cookies `__Host-` no admiten
  HTTP).
- `DATABASE_URL` obligatorio.
- `CAMERA_ENABLED` y `EVIDENCE_ENABLED` en `false` o ausentes; cualquier otro
  valor cuenta como habilitado.

En desarrollo y pruebas no hay validación nueva. Las contraseñas por defecto de
PostgreSQL no se revisan aquí porque la aplicación no las ve: las controla el
archivo de Compose.

Prueba: `uv run --locked pytest tests/test_production_config.py`.

### Cabeceras de seguridad (S2)

nginx sigue siendo autoritativo para el contenido estático; la API repite las
cabeceras en cada respuesta como defensa en profundidad:

| Cabecera | Valor |
|---|---|
| `X-Content-Type-Options` | `nosniff` |
| `Referrer-Policy` | `no-referrer` |
| `Permissions-Policy` | `camera=(), microphone=(), geolocation=()` |
| `Content-Security-Policy` | `default-src 'none'; frame-ancestors 'self'` (sólo respuestas JSON) |
| `Strict-Transport-Security` | `max-age=31536000; includeSubDomains` (sólo HTTPS) |

`Strict-Transport-Security` se emite únicamente cuando el esquema de la
solicitud es `https`; `X-Forwarded-Proto` se acepta sólo desde un par confiable
de `TRUSTED_PROXY_IPS`. `X-Request-ID` sigue viajando en la misma respuesta y no
se duplica ninguna línea. Ni `/health`, ni `/ready`, ni `/metrics` cambian de
forma.

Prueba: `uv run --locked pytest tests/test_security_headers.py`.
