# Frontend

Cáscara de producto de Assessment Studio 2.0: página de inicio, panel de personal, guía de uso y
seis espacios de trabajo. El entorno trabaja con datos de ejemplo y no contiene información de
estudiantes reales.

## Ruta rápida: panel con una base descartable

Requisitos: Docker o un PostgreSQL 17 descartable, Python/uv para el backend y Node 26.13.0 /
npm 11.20.0 para el frontend.

1. Levantá PostgreSQL en una base descartable:

   ```sh
   docker run --rm --name assessment-f1-db \
     -e POSTGRES_PASSWORD=assessment-demo \
     -e POSTGRES_DB=assessment \
     -p 5432:5432 \
     postgres:17-alpine@sha256:266d3c257594e195b309ae9d1805e54c788f1d7b375f56bf6c367aac6c917e7b
   ```

2. Migrá y sembrá datos sintéticos desde `backend/`:

   ```sh
   cd backend
   export DATABASE_URL='postgresql+psycopg://postgres:assessment-demo@127.0.0.1:5432/assessment'
   uv sync --locked
   uv run --locked alembic upgrade head
   SEED_DEMO=1 DATABASE_URL="$DATABASE_URL" uv run --locked python scripts/seed_demo.py
   ```

   El seed imprime una contraseña aleatoria compartida por las cuentas de ejemplo, los dos UUID de
   institución y los usuarios `admin@demo.test`, `docente@demo.test`, `direccion@demo.test` y
   `admin.sur@demo.test`. Guardá esa contraseña: no está escrita en el código.

3. Arrancá la API con el origen exacto del frontend:

   ```sh
   AUTH_ORIGIN='http://localhost:5173' DATABASE_URL="$DATABASE_URL" \
     uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

4. En otra terminal, arrancá Vite desde `frontend/`:

   ```sh
   cd frontend
   npm ci --ignore-scripts
   npm run dev
   ```

5. Abrí **<http://localhost:5173/app>** (no `127.0.0.1`), elegí una institución, usá una
   cuenta del seed y la contraseña impresa.

| Institución | UUID | Slug |
|---|---|---|
| Institución Norte | `00000000-0000-4000-8000-000000000001` | `demo-north` |
| Institución Sur | `00000000-0000-4000-8000-000000000002` | `demo-south` |

El formulario también acepta un UUID manual para otra institución sembrada.

## Por qué `localhost` y no `127.0.0.1`

La API exige `Origin` exacto y la sesión usa la cookie `__Host-staff_session` con `Secure`. En
navegadores, `http://localhost` es un contexto seguro, así que la cookie funciona sin desactivar
`Secure`; `http://127.0.0.1` produce un origen distinto. El proxy de desarrollo reenvía `/api` a
`http://127.0.0.1:8000` sin cambiar el `Origin` del navegador.

## Qué incluye el panel

| Pestaña | Operación | Roles |
|---|---|---|
| Grupos | Lista grupos y materias; crea grupos | Administración y docencia crean; docencia ve solo los propios |
| Nómina | Lista inscritos; previsualiza y confirma un CSV `nie,first_name,last_name` | Administración y docencia importan |
| Adecuaciones | Edita tiempo extra (0–100 %) y lectura en voz alta | Administración y docencia del grupo |
| Currículo | Lee versiones, unidades, objetivos e indicadores; administración puede cambiar la etiqueta | Lectura para cualquier miembro |
| Invitaciones | Crea invitaciones y lista su estado; muestra el token una sola vez | Solo administración |

La previsualización de nómina no escribe nada. La confirmación solo se habilita después de una
previsualización válida y el mensaje de éxito aparece únicamente cuando la API responde 200. Un
`422` muestra el sobre `{code, message}` y no declara éxito.

Al crear una invitación, la UI muestra el token una sola vez y un enlace
`/app/accept#token=…`. El token viaja en el fragmento de la URL, así que el navegador no lo envía
al servidor al abrir el enlace. `/app/accept` es público: define una contraseña de al menos 12
caracteres, acepta la invitación, intenta iniciar sesión y navega a `/app`. No guarda el token ni
la contraseña en `localStorage`, `sessionStorage` ni IndexedDB. Si el inicio de sesión automático
falla, la cuenta queda creada y la página ofrece el enlace al login. El rol `admin` no es
invitable.

El token CSRF vive solo en memoria: recargar la página vuelve al formulario de acceso. Un `401`
con `invalid_session` limpia la sesión y regresa al login.

## Límites de esta versión

- Solo se muestran las operaciones listadas. Altas de materias, membresías, borrado y publicación
  de currículo quedan fuera de esta UI.
- F1 guarda la configuración de adecuaciones; aplicarlas a un intento corresponde a F2.
- No hay campos de diagnóstico, vigilancia ni sanciones automáticas.
- La interfaz declara siempre que trabaja con datos de ejemplo; no es una entrega productiva.

## Información, navegación y guía

La página pública `/` muestra cómo preparar, aplicar y revisar una evaluación mediante un
recorrido interactivo con datos de ejemplo. El recorrido es ilustrativo: no consulta la API ni
requiere iniciar sesión. La página describe los seis espacios de trabajo y los compromisos de
privacidad. «Ingresar al panel» abre el acceso del personal y «Portal estudiantil» abre el
formulario de evaluación. La guía se mantiene dentro del área de personal.

| Ruta | Contenido |
|---|---|
| `/` | Inicio: recorrido interactivo, espacios, privacidad y accesos por rol |
| `/app` | Panel: inicio de sesión o resumen con las secciones F1 y los seis espacios |
| `/app/guia` | Guía de uso dentro de la sesión: primeros pasos, mapa de espacios, secciones y reglas |
| `/app/f2`–`/app/f7` | Evaluaciones, Soporte en vivo, Asistente de IA, Papel y QR, Libro y analítica, Classroom |
| `/app/estudiante` | Portal del estudiante (sin sesión de personal) |
| `/guia` | Ruta heredada: redirige a `/app/guia` |

La guía vive dentro de la aplicación autenticada: se abre desde el enlace «Guía» del panel y una
visita sin sesión muestra el formulario de acceso. El título del documento sigue la ruta: la
base en `/`, `Panel | …`, `Guía | …` y un título por espacio (`Evaluaciones`, `Soporte en vivo`,
`Asistente de IA`, `Papel y QR`, `Libro y analítica`, `Classroom`).

### Reglas de copy

- Español es-SV, tono de producto. Ninguna vista usa «demo», «demostración», «vista previa F1»
  ni «Fase N».
- «Vista previa» se mantiene solo cuando describe una función real: la previsualización de una
  publicación en F2 o de una publicación de Classroom en F7.
- El aviso de datos de ejemplo es exactamente: «Este entorno usa datos de ejemplo y no contiene
  información de estudiantes reales.» Se muestra en la cáscara de personal y en el portal del
  estudiante.
- La palabra «demo» permanece únicamente en identificadores técnicos del seed: el dominio
  `@demo.test`, los slugs `demo-north`/`demo-south` y `scripts/seed_demo.py`.

## Portal estudiantil F2

`/app/estudiante` es el portal del estudiante: no usa la sesión de personal ni un selector de
institución. Trabaja con datos de ejemplo y muestra el aviso correspondiente.

1. **Acceso.** El estudiante escribe el identificador de la institución, el código de la
   evaluación, su NIE y el PIN que le entregó el docente. Un NIE o PIN incorrecto devuelve un
   único mensaje genérico: la pantalla nunca revela qué campo falló. La sesión de acceso dura 30
   minutos y vive en la cookie `__Host-student_session`; el token CSRF queda solo en memoria.
2. **Intento.** Al comenzar, el servidor devuelve el intento con su plazo. La pantalla muestra una
   pregunta por vez, una lista de progreso con «Respondida»/«Sin responder», navegación anterior y
   siguiente, y un editor por tipo: selección simple y múltiple, verdadero/falso, respuesta corta,
   numérica, completar espacios, relacionar y ordenar. Relacionar usa listas desplegables y ordenar
   usa botones «Subir»/«Bajar»: los ocho tipos se completan solo con teclado.
3. **Guardado.** Cada ítem se guarda con un retardo corto y envía `expected_revision` con la
   última revisión confirmada por el servidor. Ante `revision_conflict`, la pantalla recarga el
   estado del ítem, conserva la respuesta local y avisa que queda pendiente de sincronizar.
4. **Sin conexión.** Las respuestas sin confirmar se guardan en IndexedDB (base
   `assessment-student-portal`, almacén `pending_answers`) con la clave intento + ítem, la
   respuesta, la revisión esperada y una secuencia local creciente. Al reconectar o volver a la
   pestaña se refrescan el estado y el plazo del servidor y después se vacía la cola; también se
   vacía antes de entregar. Al vaciar solo se borra la versión enviada, así que una respuesta más
   nueva nunca se pierde. El indicador muestra los estados reales: guardado, guardando, sin conexión
   con N respuestas en cola, reintentando, sesión vencida o intento cerrado.
5. **Sesión vencida.** Un `401 invalid_session` no descarta nada: la pantalla pide el PIN otra vez,
   reanuda el mismo intento y vacía la cola con la nueva sesión.
6. **Plazo.** El contador se calcula desde `deadline_at` con el desfase de reloj observado en las
   respuestas del servidor. Avisa cerca del cierre y dice explícitamente que el servidor decide el
   plazo; no existe ninguna forma de extenderlo desde el navegador.
7. **Entrega.** La entrega pide confirmación, vacía la cola, usa una sola `Idempotency-Key` por
   intento de envío y la reutiliza en los reintentos. Si el servidor responde `attempt_expired`, la
   pantalla explica que las respuestas quedaron guardadas y que el plazo venció. El recibo muestra
   intento, código, versión, estado y hora del servidor, sin nota ni respuestas correctas.

El portal nunca pide ni muestra claves de respuesta. No guarda NIE, PIN, tokens ni claves en
`localStorage`, `sessionStorage` ni IndexedDB; solo guarda respuestas pendientes. Las formas de
solicitud y respuesta salen de `backend/app/attempts/api.py`, `store.py` y del contrato de
calificación de `backend/app/grading/domain.py`.

## Soporte en vivo F3

La ruta `/app/f3` la monta el shell de la aplicación dentro de una sesión de personal ya
autenticada y recibe la `Session` de `src/api.ts`. No hay formulario de acceso: el panel pide
`GET /auth/me` para tener el token CSRF en memoria y, si la sesión no es válida, solo muestra un
aviso.

**Panel del personal.** Elegí una asignación y filtrá por estado del intento y por conexión técnica.
La tabla muestra estudiante, código externo, estado, conexión (`Conectado` / `Con retraso` / `Sin
conexión`), último contacto, plazo, avance `respondidas de total`, incidencias abiertas y mensajes
sin leer. El panel declara explícitamente que la conexión es una señal técnica y no una prueba de
fraude, y que no existe cámara, video ni biometría: muestra estados, no imágenes. Una pausa se
marca con `En pausa`; nunca se deduce de una señal automática.

**Línea de tiempo.** El botón «Línea de tiempo» abre un panel lateral por intento con incidencias
(con `Resolver incidencia` y una nota obligatoria de hasta 500 caracteres), mensajes, comandos con
actor, motivo y resultado, y los formularios de comando: pausar, reanudar, mensaje (cuerpo de hasta
500 caracteres con contador visible), extender (60–3600 s), habilitar nuevo intento y reemplazar un
ítem sin responder. El reemplazo lista los `unanswered_items` con su posición y enunciado y, para el
ítem elegido, sus `replacement_candidates` del mismo tipo (versión, fragmento del enunciado y
puntos); si no hay candidatos lo explica en lugar de fallar. Solo se reemplaza un ítem que el
estudiante todavía no respondió y el reemplazo nunca es automático. Todo comando exige motivo
(1–500) y envía una `Idempotency-Key` que se genera una vez por envío y se reutiliza al reintentar.
Dirección ve el panel en solo lectura; los comandos son del docente autor, administración y
supervisión.

**Transporte.** El panel abre un WebSocket por asignación en `/ws/v1/assignments/{id}`, espera el
frame `snapshot` y aplica `attempt_updated`, `incident_open`, `incident_resolved`, `message` y
`command`. Un salto de secuencia, un frame sin `sequence`, una reconexión o un cierre transitorio
(`1006`, `1011`) reconstruyen el estado por REST y lo anuncian con «Estado reconstruido desde el
servidor.». Los códigos `4401`, `4403`, `4404` y `4408` significan revocación —`4408` es la
revalidación de la sesión de personal, no un timeout— y detienen el panel con un mensaje explícito;
el reintento tiene backoff con tope y, tras seis intentos, se detiene y ofrece «Reconectar». El cliente envía `{"type":"ping"}` cada 20 s y cierra como obsoleto si no recibe
frames durante 60 s.

**Estudiante.** Antes de comenzar, el portal muestra una revisión opcional de capacidades
(conexión, almacenamiento local, pantalla completa y presencia de la API de cámara). Nunca solicita
permiso de cámara, nunca abre un flujo de video y nunca bloquea el intento: cada capacidad faltante
se responde con una alternativa equivalente, y las señales se describen como técnicas y no
confirmadas. Durante el intento el portal informa transiciones de visibilidad, pantalla completa y
red en lotes de hasta 20 eventos con `event_id` propio, vaciados cada 5 s o en el cambio de
pestaña.

El estado de soporte (`paused`, `paused_at`, `extra_attempts`, `deadline_at` y mensajes) viene de
`GET /api/v1/student/attempts/{id}/support`, una ruta aditiva: el portal lo consulta al cargar el
intento, cada 15 s mientras el intento está abierto y la pestaña visible, y después de confirmar un
mensaje o de un `409 attempt_paused`. Una pausa reemplaza la pregunta por el panel de pausa: el
plazo se detiene, la respuesta queda encolada en IndexedDB y se envía al reanudar. El contador usa
el `deadline_at` del soporte (no el del intento, que puede quedar viejo tras una reanudación) y se
actualiza cuando el sondeo trae un plazo nuevo. Entregar sigue disponible durante la pausa, con la
misma confirmación y sin descartar las respuestas guardadas. La bandeja de mensajes permite
confirmar lectura con `POST .../messages/{message_id}/ack`.

**Límite de desarrollo.** El proxy de Vite reenvía `/api`; el WebSocket `/ws` todavía necesita su
propia entrada `ws: true` en `vite.config.ts` para un recorrido manual con `npm run dev`. En el
build de producción servido por el mismo origen, el panel calcula la URL del socket desde
`window.location` y no necesita proxy.

## Espacio docente F2 (T5, slice A)

La ruta `/app/f2` la monta el shell de la aplicación dentro de una sesión de personal ya
autenticada. El workspace no muestra un formulario de acceso: pide `GET /auth/me` para obtener el
token CSRF en memoria y, si la sesión no es válida, solo muestra un aviso.

| Pestaña | Operación |
|---|---|
| Banco de preguntas | Lista y filtra; crea preguntas de los ocho tipos objetivos con su clave; crea versiones inmutables; inspecciona una versión |
| Evaluaciones | Crea borradores, compone versiones con ítems y `max_points` (dos decimales), previsualiza sin claves y publica con confirmación explícita |
| Asignaciones | Crea la asignación con grupo, versión publicada, ventana, duración, intentos y política; genera PIN por inscripción |
| Panel de estado | Estado técnico por estudiante, último contacto, puntos/nota o `null`, descarga del CSV del grupo con la sesión autenticada |
| Revisión | Califica respuestas objetivas y registra revisiones manuales pendientes o confirmadas con motivo; muestra la revisión anterior |
| Auditoría | Eventos recientes de solo lectura para administración y dirección; docencia ve un estado explicativo sin consulta |

Decisiones y límites:

- Las claves de respuestas solo se muestran al docente autor. Una cuenta que combina docencia con
  administración o dirección recibe solo resúmenes: no puede ver claves ni autorar ítems. Para
  autorar, usá una cuenta exclusivamente docente. Es una decisión de autorización aceptada en T1,
  no un defecto de esta interfaz.
- El token CSRF, las claves, los PIN y el NIE no se guardan en `localStorage`, `sessionStorage` ni
  IndexedDB. Los PIN viven solo en el estado del componente y desaparecen al cerrar el bloque.
- Publicar es irreversible; la UI exige marcar la confirmación antes de enviar.
- La vista previa lee la versión de evaluación, que nunca incluye claves de respuestas.
- El panel de estado es técnico: distingue ausente, pendiente y cero, y no infiere fraude ni
  atención.
- La auditoría es append-only y la interfaz no ofrece edición ni borrado.
- Solo se ofrecen como asignables las versiones publicadas más recientes de cada evaluación,
  porque la API no enumera versiones anteriores de una evaluación.
- Los errores de mutación se muestran con su código y un mensaje en español; nunca se muestra el
  HTML o el texto crudo del servidor.

## Checks

Desde `frontend/`:

```sh
npm run lint
npm run typecheck
npm run build
npm exec -- playwright install chromium firefox webkit
npm run test:smoke
```

`tests/home.spec.ts` comprueba la página de inicio: título base, hero con el CTA a `/app`, los
tres momentos, los seis espacios y los cuatro compromisos de privacidad. `tests/guide.spec.ts`
comprueba que `/guia` redirige a `/app/guia`, que la guía solo se alcanza con sesión desde el
panel, su mapa de espacios y reglas, y pasa axe en el panel autenticado con la sesión simulada.

`tests/f1-demo.spec.ts` es un test de contrato de UI: intercepta la API con `page.route` para
verificar login, pestañas, manejo de `401`/`422` y que el token CSRF no quede en
`localStorage`/`sessionStorage`. No prueba la API real, las cookies ni la base de datos; para eso
usá el recorrido manual con la API sembrada.

`tests/f1-invitations.spec.ts` es también un contrato de UI con `page.route`: cubre la pestaña
solo para administración, la creación con token mostrado una vez y enlace con hash, la ausencia
del token en el almacenamiento del navegador, la aceptación con token y login, el sobre
`{code, message}` para token inválido o vencido, la validación de 12 caracteres y la visita sin
token. No prueba la API real, el vencimiento ni la base de datos.

`tests/f2-student.spec.ts` cubre el portal estudiantil con `page.route`: mensaje genérico de
acceso, inicio del intento con contador, una respuesta de cada uno de los ocho tipos (incluido el
recorrido solo con teclado), recuperación de `revision_conflict`, cola sin conexión con
`context.setOffline` y vaciado al reconectar, reingreso con PIN que conserva la cola, reutilización
de la `Idempotency-Key` en la entrega, mensaje de entrega fuera de plazo y recibo sin nota.
Comprueba además que `localStorage`, `sessionStorage` e IndexedDB no contienen PIN, NIE, CSRF ni
claves de respuesta. No prueba la API real, las cookies ni la base de datos.

`tests/f2-teacher.spec.ts` cubre el espacio docente con `page.route`: creación de una pregunta de
selección simple con su clave, confirmación explícita antes de publicar y vista previa sin claves,
creación de una asignación con la tabla de PIN de una sola vez, estados ausente/pendiente/cero en
el panel, revisión manual pendiente y luego confirmada con la revisión anterior visible, y la
auditoría restringida a administración (con un estado explicativo y sin consulta para docencia).
También comprueba que el token CSRF y los PIN no quedan en `localStorage` ni `sessionStorage`. La
ruta `/app/f2` la conecta el shell; el test la recorre con el formulario de acceso del panel. No
prueba la API real, las cookies ni la base de datos.

`tests/f3-live.spec.ts` cubre el panel de soporte con `page.route` y `page.routeWebSocket`:
render del `snapshot` con conexión técnica, avance e incidencias; un frame `incident_open` que
actualiza el chip sin refetch; un salto de secuencia que fuerza el refetch REST y muestra «Estado
reconstruido desde el servidor.»; un frame duplicado que no crea una fila extra; un cierre `4403` y
un cierre `4408` que muestran la revocación y no reconectan; un comando de pausa con motivo y una
`Idempotency-Key` reutilizada en el reintento; y la resolución de una incidencia con su nota. La
ruta `/app/f3` la conecta el shell.

`tests/f3-replace-item.spec.ts` cubre el reemplazo de ítem con `page.route`: lista los
`unanswered_items` reales por posición y enunciado, ofrece los `replacement_candidates` del mismo
tipo con versión, fragmento y puntos, envía `replace_item` con el `question_version_id` elegido y una
sola `Idempotency-Key`, muestra el resultado auditado y vuelve a pedir la línea de tiempo; un ítem
sin candidatos muestra una explicación y deja el envío deshabilitado.

`tests/f3-student.spec.ts` cubre el soporte del lado estudiante con `page.route`: la copia del
preflight opcional sin solicitar la cámara, la pausa que conserva la respuesta en cola y la envía al
reanudar (con intento adicional visible), el contador que sigue el `deadline_at` del soporte tras una
reanudación, la entrega alcanzable durante la pausa sin perder la respuesta en cola, la bandeja de
mensajes con `Confirmar lectura`, y un lote de eventos duplicado que se informa como deduplicado sin
mostrar errores.

`tests/f7-pwa.spec.ts` cubre la PWA contra el build de producción (`vite preview`, porque el
service worker sólo se registra con `import.meta.env.PROD`): el enlace al manifiesto, los dos
`theme-color`, el manifiesto es-SV instalable (`start_url` `/app`, `display` `standalone`,
`#4f46e5`/`#f1f5f9`), los iconos deterministas de `public/icons/`, el registro en `/sw.js` con
alcance `/`, el precacheo del app shell, la ausencia de respuestas `/api/*` en Cache Storage tras
una llamada real (con `caches.keys()` y `cache.match`), el respaldo `offline.html` en una
navegación sin conexión, el borrado de cachés viejas al activar y el aviso de instalación. En
Firefox, `context.setOffline` no alcanza el `fetch` del service worker, así que la navegación
offline real se ejecuta sólo en Chromium y el documento offline precacheado se verifica en el
resto. También comprueba que el portal estudiantil muestra el aviso persistente sin conexión, sin
una segunda cola y sin inventar un recibo.

`tests/f7-classroom.spec.ts` cubre el panel de Classroom con `page.route` y las formas reales de
`backend/app/integrations/classroom/api.py`: estado deshabilitado con autorización institucional y
exportación manual, vista previa del servidor (`job_id`, curso, tarea, evaluación) y publicación
sólo tras confirmar el `job_id`, `task_not_owned` (T12) con la exportación manual, y
`permission_denied`. No prueba OAuth, credenciales ni la API real de Classroom.

El humo usa el build de producción en loopback (puerto 4173). En Ubuntu, si faltan dependencias
del sistema, consultá los requisitos de Playwright antes de instalarlas. Si la versión de
Playwright no tiene su binario de WebKit descargado (`browserType.launch: Executable doesn't exist
at …/webkit-2388/pw_run.sh`), los 94 casos de WebKit fallan antes de cargar la aplicación: es un
problema del entorno, no del código. `npm exec -- playwright install chromium firefox webkit`
instala los binarios que falten.

## Asistente de IA y biblioteca curada F4

`/app/f4` muestra cuatro pestañas para el personal — **Generar ítems**, **Revisar candidatos**,
**Sugerir puntuación** y **Biblioteca curada** — y una quinta, **Configuración**, solo para el rol
`admin`. El shell ya la conecta con `AiWorkspace` de `src/f4/AiWorkspace.tsx`; la ruta no existe
fuera de una sesión autenticada y la pestaña de configuración no se renderiza para otros roles.

1. **Proveedor deshabilitado por defecto.** El backend ejecuta el trabajo en la petición y el `202`
   trae el estado final (`succeeded` o `failed`) sin `error_code` ni `result`; el cliente lee el
   detalle una vez para mostrar el código saneado. Un trabajo `queued` o `running` se sondea con un
   límite visible. `provider_disabled` explica el camino manual y enlaza al banco de preguntas;
   `timeout`, `invalid_output` e `invalid_suggestion` se muestran como errores accionables. El
   formulario acepta `objective` e `indicator` opcionales (hasta 300 caracteres cada uno) y los envía
   solo cuando no están vacíos; un `422 invalid_request` por un valor demasiado largo o con
   caracteres de control se muestra junto al campo correspondiente, con `aria-invalid`, en lugar de
   como un fallo silencioso. La copia aclara que la API no afirma alineación curricular salvo que se
   proporcione una fuente.
2. **Candidatos sin publicar.** El `payload` del candidato tiene exactamente las ocho claves de
   contenido (`type`, `stem`, `body`, `answer_key`, `points`, `bloom`, `difficulty`, `tags`). La
   materia viaja como `subject_id` de nivel superior al aceptar, nunca dentro del `payload`. Cada
   candidato muestra tipo, enunciado, puntos, validaciones y, si ya se decidió, el motivo y la
   versión creada. El docente puede editarlo con el editor de los ocho tipos del banco, aceptarlo
   (crea una versión normal con el docente como autor) o rechazarlo con un motivo. Aceptar envía
   `payload` solo cuando el candidato fue editado; una aceptación sin cambios conserva
   `edited=false` y el servidor usa el contenido guardado. Aceptar no publica ninguna evaluación y
   solo el docente autor del trabajo puede decidir.
3. **Sugerencia de puntuación.** Se envían `{stem, criteria, answer}` con la forma exacta del
   backend. La pantalla advierte que no se incluyan datos personales. La tabla muestra puntos por
   criterio acotados por el servidor, justificación, incertidumbre (`low`/`medium`/`high`) y el
   total calculado por el servidor. Un criterio por encima del máximo falla con
   `invalid_suggestion`; la UI no muestra ningún estado aprobado. La nota final la registra el
   docente en la revisión manual.
4. **Biblioteca curada.** El ítem es plano: `subject_id`, `type`, `stem`, `body`, `points`, `bloom`,
   `difficulty`, `tags`, `license`, `alt_text`, `source`, `status`, autoría y revisión. No hay
   `title`, `payload` anidado ni `attribution`: el título visible es el enunciado y la atribución se
   deriva de `source` y del id del ítem. Los estados son `draft`, `in_review`, `approved` y
   `rejected`. El autor o curaduría editan y envían borradores; **solo curaduría** aprueba o rechaza,
   y el rechazo exige una nota. Las demás cuentas ven los estados sin controles de aprobación.
   Importar un ítem aprobado pide confirmación, muestra la atribución derivada y crea una versión
   nueva en el banco; el `201` devuelve la pregunta/versión creada y la etiqueta `biblioteca` cuando
   el límite de etiquetas lo permite. Solo docencia crea e importa. `alt_text` es un metadato de
   accesibilidad: las imágenes y su carga llegarán con la fase de almacenamiento, así que el
   formulario no insinúa una carga de archivos que todavía no existe.
5. **Configuración por institución (solo administración).** La pestaña **Configuración** lee
   `GET /tenants/{tid}/ai/settings` y escribe `PUT` con `{provider, daily_job_quota}`; ninguno de
   los dos lleva claves ni tokens. Muestra el proveedor efectivo y su origen («Institución» cuando
   la institución eligió, «Entorno del despliegue» cuando hereda), el valor predeterminado del
   despliegue y el tiempo máximo por trabajo en segundos. El proveedor se elige entre «Heredar del
   entorno», «Deshabilitado» y «Sintético (sin red)»; el cupo diario se hereda o se fija con un
   número entero entre 0 y 10000, con el uso de hoy (`used_today` de `effective_quota`), la
   advertencia `limit_reached` y la nota de que un cupo de 0 bloquea todos los trabajos. Guardar usa
   el flujo CSRF autenticado, muestra la respuesta del servidor y refresca la configuración con una
   lectura nueva; un `403 permission_denied` y un `422` se explican con un mensaje propio. La copia
   aclara que un proveedor real con credenciales es un paso de operación en el backend, que la
   pantalla nunca pide ni guarda claves de API y que deshabilitar la IA no impide rendir, entregar
   ni calificar: el camino manual siempre existe.

Todas las pestañas repiten el mismo límite: proveedor deshabilitado por defecto, solo datos
sintéticos y la IA nunca decide la nota final. El token CSRF vive solo en memoria; ninguna clave de
respuestas, PIN o token se guarda en `localStorage`, `sessionStorage` o IndexedDB. La API omite
`answer_key` para quien no es autor ni curaduría y para el resumen de administración/dirección.

Campos reales consumidos: `job_view` (incluido `request` para el docente autor), `candidate_view`
(incluidos `rationale`, `decided_by`, `decided_at`, `question_id`, `question_version_id`),
`item_view`/`question_view` del banco y `ai_settings_view` (`provider`, `effective_provider`,
`deployment_provider`, `daily_job_quota`, `effective_quota`, `deployment_quota`, `used_today`,
`limit_reached`, `timeout_seconds`). La solicitud de generación usa `topic`, `instructions`,
`objective`, `indicator`, `subject_id`, `subject`, `bloom`, `difficulty`, `count`, `types`,
`language` y `points`; `objective` e `indicator` solo se envían si no están vacíos. El backend no
expone un título ni una atribución de biblioteca: la UI los deriva del enunciado, `source` y el id,
sin inventar campos.

`tests/f4-ai.spec.ts` cubre con `page.route` las formas reales: generación con detalle terminal,
tema obligatorio e instrucciones/objetivo/indicador opcionales omitidos, objetivo e indicador
enviados cuando se completan, `422` por objetivo demasiado largo mostrado como error de campo,
explicación de `provider_disabled`, fallo por `timeout`, aceptación de un candidato con `payload`
editado y `subject_id` superior, aceptación sin cambios sin `payload` más rechazo con motivo,
sugerencia por encima del máximo rechazada por el servidor sin estado aprobado, tabla de sugerencia
exitosa, gating de curaduría, aprobación e importación con atribución derivada, copia de `alt_text`
como metadato y creación de un borrador plano. No prueba el proveedor real, las cuotas, la base de
datos ni las cookies.

`tests/f4-ai-settings.spec.ts` cubre con `page.route` la pestaña de configuración: la administración
ve la pestaña con el proveedor efectivo, su origen, el valor del despliegue, el tiempo máximo y el
uso de hoy; elegir «Deshabilitado» guarda con el token CSRF, muestra el nuevo proveedor efectivo y
refresca; un cupo propio de 12 guarda y actualiza la línea de uso; `limit_reached` muestra la
advertencia; docencia no ve la pestaña; un `403` y un `422` muestran mensajes propios. No prueba la
auditoría real, el aislamiento entre instituciones ni las cookies.

## Papel, versiones y digitación F5

`/app/f5` expone tres pestañas dentro de la sesión de personal: **Versiones**, **Impresión** y
**Digitación**. La ruta la monta el shell con `HybridWorkspace` de `src/f5/HybridWorkspace.tsx` y
recibe la `Session` de `src/api.ts`. Todas las pestañas declaran el mismo límite: datos sintéticos,
hojas sin datos personales impresos y ninguna clave de respuesta en el navegador.

1. **Versiones.** Elegí una asignación publicada con el selector superior y creá A/B con una lista
   de etiquetas. La API acepta entre una y cuatro etiquetas de una a ocho letras mayúsculas y
   devuelve `VariantView`; la pestaña pide el detalle de cada versión para mostrar el mapeo
   congelado: posición, tipo, `max_points` y `option_order`. El orden de opciones se muestra con las
   mismas letras A/B/C que usa el documento impreso. Crear versiones no modifica la versión
   publicada ni los intentos existentes.
2. **Impresión.** El botón abre
   `/api/v1/tenants/{tid}/assignments/{aid}/print/{variant_id}` con `window.open` y
   `noopener,noreferrer` en una pestaña nueva, y se habilita cuando la versión elegida ya tiene al
   menos una hoja: el documento incluye una hoja de respuestas por código. El PDF sale del diálogo
   de impresión del navegador; la exportación a Word queda fuera de F5 porque no hay una librería
   segura y un `.docx` falso sería peor que no exportar. Se pueden crear hojas individuales (con o
   sin estudiante) o generar una por inscripción con `POST .../sheets/generate`. La tabla muestra
   código, versión, estudiante y estado del intento. Una fila sin estudiante ofrece un selector con
   la nómina del grupo y «Asignar»: la llamada es
   `POST /api/v1/tenants/{tid}/paper/sheets/{sheet_id}/assign` con `{"student_id"}` y exige docente
   autor, CSRF y origen. Una hoja sin estudiante no se puede digitar; la asignación se rechaza con
   `409 sheet_already_entered` si la hoja ya tiene entradas y con `422` si el estudiante no
   pertenece al grupo. Los códigos se pueden copiar; no llevan datos personales ni credenciales.
3. **Digitación.** Se busca la hoja por su código. La vista de papel trae `variant_id`,
   `assignment_code`, estudiante e intento, pero no los ítems: la pestaña pide el detalle de la
   versión y arma un editor por ítem. Selección simple y múltiple usan las letras impresas; verdadero
   o falso, respuesta corta y numérica reutilizan los editores del portal estudiantil. Completar
   espacios, relacionar y ordenar usan un editor de texto JSON validado por el servidor, porque la
   API de papel no envía los cuerpos de los ítems. La digitación es una acción del personal: se hace
   después de la aplicación y no depende de la ventana en línea del estudiante. Cada envío usa una
   sola `Idempotency-Key` y la reutiliza en los reintentos; una corrección usa una clave nueva. La
   respuesta real del servidor (`earned_points`, `max_points`, `score`, `graded_at`, `status`,
   `item_count`, `outcome`) alimenta el resultado y la nota de auditoría derivada del evento
   `paper.entry`; un `409 entry_conflict` y un `422 invalid_entry` se muestran con su código y
   mensaje en español. La corrección conserva la calificación anterior y el registro previo en la
   auditoría; mientras la corrección parcial no esté habilitada en el servidor, la hoja se vuelve a
   digitar completa y, cuando llegue, solo las respuestas modificadas generarán una revisión nueva.

**Roles.** Docencia crea versiones y hojas, asigna estudiantes y digita. `admin` y `director`
pueden leer versiones, imprimir (cuando hay hojas) y consultar hojas, pero sus controles de
creación, asignación y digitación quedan deshabilitados y la pantalla declara «Supervisión de solo
lectura».

**Iframe (T14).** En `/app/estudiante`, si `window.top !== window.self`, el portal muestra
`FrameNotice`: explica que la evaluación debe abrirse en su propia pestaña, ofrece un enlace
`target="_blank"` con `rel="noopener noreferrer"` a la dirección actual y una instrucción de copiar
la dirección. No intenta escapar del marco, no navega a la página contenedora, no infiere intención
ni bloquea la salida.

**Campos reales consumidos.** `VariantView` (`id`, `label`, `item_count`, `created_at`),
`VariantDetailView` (`id`, `exam_version_id`, `label`, `created_at`, `items`), `VariantItemView`
(`item_id`, `position`, `question_version_id`, `type`, `max_points`, `option_order`), `SheetView`
(`id`, `code`, `variant_id`, `variant_label`, `student`, `attempt_id`, `attempt_status`), con
`student` (`id`, `external_id`, `first_name`, `last_name`), `PaperSheetView` (`code`,
`assignment_id`, `assignment_code`, `exam_version_id`, `variant_id`, `variant_label`, `student`,
`attempt`) y el resultado de digitación (`sheet_code`, `attempt_id`, `status`, `earned_points`,
`max_points`, `score`, `graded_at`, `item_count`, `outcome`). Las solicitudes envían `labels`;
`variant_id` y `student_id` opcional; `student_id` para asignar una hoja por su `SheetView.id`; y
`answers[{item_id, response}]`. La asignación devuelve la hoja actualizada y usa `409
sheet_already_entered` o `422` según el contrato. No se envían ni guardan claves de respuesta.

`tests/f5-hybrid.spec.ts` cubre con `page.route` las formas anteriores: creación A/B y mapeo
congelado con su orden de opciones, apertura del documento de impresión con URL y pestaña nueva,
creación individual y por grupo con la tabla de códigos, asignación de una hoja sin estudiante con
`POST .../assign`, los errores `409 sheet_already_entered` y `422` por un estudiante fuera del
grupo, el modo de solo lectura de `admin`/`director` (controles deshabilitados, impresión disponible
con hojas y ninguna mutación), digitación con reutilización de la `Idempotency-Key` en un reintento,
corrección con clave nueva y aviso de que la calificación previa se conserva en la auditoría, y los
errores `409 entry_conflict` y `422 invalid_entry`. `tests/f5-iframe.spec.ts` sirve una página de
prueba que embebe `/app/estudiante` y comprueba el aviso, la ausencia del aviso fuera del marco y
que el enlace abre otra pestaña sin mover la página contenedora. Ninguno prueba la base de datos,
las cookies, el QR ni el CSS de impresión.

## Libro, analítica y repaso F6

`/app/f6` expone cuatro pestañas dentro de la sesión de personal: **Analítica**, **Libro**,
**Exportación** y **Repaso**. La ruta la monta el shell con `AnalyticsWorkspace` de
`src/f6/AnalyticsWorkspace.tsx` y recibe la `Session` de `src/api.ts`. Todas las pestañas declaran
el mismo límite: el intento oficial es sólo para analítica, un indicador sin denominador válido se
muestra como «No calculable» con su motivo, la ausencia no es cero y nada se publica
automáticamente.

1. **Analítica.** Con una asignación elegida, el selector superior fija la política del intento
   oficial (`last`, `best` o `selected`). `selected` exige elegir un intento de la lista real de
   `GET .../assignments/{aid}/attempts`: la UI no lo infiere ni envía `attempt_id` con otra
   política, y el servidor rechaza ambas cosas. La vista muestra siempre `n` elegibles, respondidos
   y faltantes, y la tabla por ítem con acierto, parcial, dificultad, discriminación, banderas y
   respuestas contabilizadas. `difficulty` es la proporción de acierto `p` que devuelve la API
   (menor = más difícil), no `1 − p`. Si la API devuelve `null`, la celda dice «No calculable» y el
   código del motivo (`insufficient_n`, `no_variance`, `insufficient_items`); nunca se imprime un
   número inventado. Los distractores llegan como `{option_id, count, share}` sin etiqueta: la UI usa
   A/B/C en el orden declarado, muestra el conteo y el porcentaje en una barra y deja el id en el
   `title`. El bloque de confiabilidad informa alfa, `K` y `n` con la misma regla y advierte que el
   alfa no prueba validez. Una discriminación negativa se marca para revisión; la UI no afirma que
   la clave esté mal.
2. **Libro.** Lista las políticas por período con versión y estado (`status`: `draft` o
   `published`). El editor sólo acepta categorías en la forma que valida el servidor (minúsculas,
   números, guion o guion bajo) y pesos que sumen 100 %; muestra la suma actual y bloquea el
   guardado. Crear usa `POST .../gradebook/policies`, editar un borrador `PATCH
   .../policies/{id}` (el servidor responde `409 policy_published` si ya está publicada) y publicar
   pide confirmación explícita con `POST .../policies/{id}/publish`. La precedencia de recuperación
   es `original` o `recovery`, los dos valores del servidor. Las entradas muestran estudiante,
   categoría, etiqueta, puntos, máximo, estado, origen y si recupera otra entrada; los estados son
   `Ausente`, `Pendiente` y `Confirmada`, y una entrada sin puntos imprime «—», nunca `0.00`. La
   tabla de totales es la del servidor por estudiante (`weighted`, `final`, `confirmed`, `pending`,
   `absent`): la nota ponderada usa sólo confirmadas, las pendientes no entran en el cálculo y las
   ausentes tampoco suman; la nota final queda vacía mientras exista una pendiente o una ausencia
   que la política no declare cero. El formulario manual envía `policy_id`, `student_id`,
   `period_label`, `category`, `source` (`evaluation`, `manual` o `recovery`), `label`, `points`,
   `max_points` y `status`, más `assignment_id` cuando el origen es evaluación y `supersedes_id`
   cuando el origen es recuperación; sólo una entrada confirmada lleva puntos.
3. **Exportación.** Descarga el CSV con la cookie de la sesión (`GET
   .../gradebook/export?period=&group=`), sin enlace público, y el período es obligatorio en la
   API. El texto explica que el servidor filtra por institución, grupo y período y que cada celda
   sale con protección de fórmulas para que una hoja de cálculo no ejecute el contenido.
4. **Repaso.** Toma los ítems difíciles de la vista de analítica: la bandera `hard` del servidor
   o una dificultad (`p`) de 0.35 o menos. La comparación va en la dirección del índice, así que un
   ítem con 75 % de acierto (`difficulty` 0.75) no se ofrece. Exige al menos un ítem y una
   confirmación explícita, y crea un borrador con `POST .../assignments/{aid}/review-draft` y
   `{item_ids}`. La respuesta trae `draft_id`, `review_draft_id`, `item_count` e `item_ids` (nunca
   claves): la UI muestra el borrador, su estado no publicado, el conteo y cada ítem incluido con
   su posición y tipo. Si una versión anterior del servidor omite `item_ids`, cae a los ítems que
   el docente eligió y nunca inventa una lista. Declara que no incluye claves de respuesta y que no
   se publicó nada.

**Roles.** La administración crea y publica políticas y también registra entradas; docencia
registra entradas y crea el borrador de repaso. El comité, la dirección y la supervisión consultan
la analítica, el libro y la exportación, pero sus controles de escritura no se renderizan. El
servidor valida cada llamada de todos modos: el comité no está en los roles de lectura de la
analítica ni del libro.

**Campos reales consumidos.** Analítica: `assignment` (`id`, `code`, `group_id`,
`exam_version_id`, `version`), `policy`, `n` (`eligible`, `answered`, `missing`), `items[]`
(`item_id`, `position`, `type`, `max_points`, `correct_rate`, `partial_rate`, `answered`,
`distractors[{option_id, count, share}]`, `difficulty`, `discrimination`, `flags`, `reason`),
`reliability` (`alpha`, `k`, `n`, `reason`) y `generated_at`. Políticas: `id`, `period_label`,
`version`, `status`, `weights[{category, weight}]`, `absent_as_zero`, `recovery_precedence`,
`created_at`, `published_at`. Libro: `period`, `policy`, `entries[]` (`id`, `policy_id`,
`student_id`, `period_label`, `category`, `source`, `assignment_id`, `attempt_id`, `label`,
`points`, `max_points`, `status`, `supersedes_id`, `created_at`) y `totals[]` (`student_id`,
`external_id`, `first_name`, `last_name`, `weighted`, `final`, `pending`, `absent`, `confirmed`).
Borrador de repaso: `draft_id`, `review_draft_id`, `item_count`, `item_ids`. Los nombres de
estudiante del libro salen de la nómina del grupo porque la entrada no los repite.

`tests/f6-analytics.spec.ts` cubre con `page.route` las formas anteriores: tabla de analítica con
`n`, acierto, dificultad y una discriminación `null` con su motivo, barra de distractores por
`share` y bloque de confiabilidad con la advertencia de validez; la regresión de repaso que sólo
ofrece ítems difíciles (bandera `hard` o `difficulty` 0.20) y excluye uno con 75 % de acierto; creación de una política por
administración con validación de pesos que deben sumar 100, edición de borrador por `PATCH` y
publicación con confirmación; estados ausente, pendiente y cero confirmado separados; totales por
estudiante con 7.40 y pendientes o ausentes informados aparte; exportación CSV con período y grupo
en la consulta; creación del borrador de repaso con `item_ids`, ids devueltos y ausencia de claves
y de publicación; modo de sólo lectura de dirección; y registro manual de una entrada con estado
pendiente. No prueba la base de datos, el alfa real, las cookies ni la autorización del servidor.

## PWA, offline y Classroom F7

**Manifiesto y temas.** `public/manifest.webmanifest` declara `name`, `short_name`, `lang`
`es-SV`, `start_url` `/app`, `scope` `/`, `display` `standalone`, `id` `/app` y los iconos
`public/icons/` (`icon.svg`, `icon-192.png`, `icon-512.png` y `icon-maskable-512.png`). El
manifiesto tiene un solo `theme_color`/`background_color`; usa el par del tema claro
(`#4f46e5`, primario de `assessment-light`, y `#f1f5f9`, su `base-200`). El tema oscuro se cubre
con dos `meta name="theme-color"` con `prefers-color-scheme` en `index.html` (`#4f46e5` claro,
`#1e293b` oscuro, el `base-100` del tema oscuro). Los iconos se generan desde los SVG del mismo
directorio, sin recursos externos:

```sh
cd frontend/public/icons
rsvg-convert -w 192 -h 192 icon.svg -o icon-192.png
rsvg-convert -w 512 -h 512 icon.svg -o icon-512.png
rsvg-convert -w 512 -h 512 icon-maskable.svg -o icon-maskable-512.png
```

**Service worker (`public/sw.js`, sin paso de build).** Precaches sólo el app shell (`/`, `/app`,
`/app/estudiante`, la ruta heredada `/guia`, `/manifest.webmanifest`, `/offline.html`) y, al
instalar y activar, resuelve del HTML construido los `/assets/*` versionados
(`refreshShellAssets`) para que un build nuevo reemplace los nombres anteriores. La guía
autenticada vive en `/app/guia`: se abre con el panel y no tiene una entrada propia en la caché
del shell. Una navegación con conexión la resuelve el navegador; sólo
cuando `self.navigator.onLine` es falso el worker responde desde la caché del shell o, si la ruta no
está precacheada, con `offline.html`. Esa condición evita poner al worker en medio de cada
petición conectada: el tráfico de la app queda visible en devtools y en las pruebas de contrato.
`/api/` y `/ws/` se devuelven intactos (sin `respondWith`), nunca se guardan, y tampoco se cachea
ninguna respuesta con `Cache-Control: no-store/private`, `Set-Cookie` o `X-Exam-Data`. Al activar
se borran las cachés `assessment-studio-*` que no son la versión actual; las cachés de otro origen o
de otra app no se tocan. Si cambia el HTML del shell hay que subir `CACHE_VERSION` para forzar
instalación.

**Registro y actualización.** `src/main.tsx` registra el worker sólo con `import.meta.env.PROD`
(scope `/`), así que `npm run dev` nunca lo activa. Una versión nueva queda en espera: la página
muestra «Hay una versión nueva de la aplicación» con «Actualizar ahora», que manda `SKIP_WAITING` y
recarga una sola vez cuando el nuevo worker toma el control. Nunca hay recarga automática y la
recarga manual no borra la cola de F2 (vive en IndexedDB). «Instalar aplicación» usa
`beforeinstallprompt` cuando el navegador lo ofrece; cuando no, explica la instalación desde el menú
del navegador. `offline.html` es una página estática es-SV que recuerda que las respuestas guardadas
siguen en el equipo y que el servidor decide el plazo.

**Sin conexión en el portal estudiantil.** `src/f2/student/OfflineNotice.tsx` muestra un aviso
persistente cuando `navigator.onLine` es falso: las respuestas se guardan en este dispositivo, se
envían al volver la conexión y el servidor decide el plazo. No agrega almacenamiento ni una segunda
cola: la única cola sigue siendo `src/f2/student/queue.ts` y una entrega fuera de plazo no se
acepta en el cliente ni se inventa en el servidor.

**Panel de Classroom.** `src/f7/ClassroomPanel.tsx` consume el contrato real del adaptador
deshabilitado por defecto: `GET /api/v1/tenants/{tid}/classroom/status` (sólo administración)
devuelve `{configured, provider, reason}`; con `configured: false` explica que publicar requiere
credenciales del proyecto y autorización institucional y ofrece la exportación manual
(`/app/f6`). Con el adaptador habilitado pide `ID` de curso y tarea, prepara la vista previa con
`POST .../classroom/publish` `{assignment_id, course_id, task_id?}` (`job_id`, `status`
`preview`, curso, tarea, evaluación, `expires_in_seconds`) y sólo publica al confirmar con
`POST .../classroom/publish/{job_id}/confirm`, que envía únicamente el `job_id`. La vista previa se
consume una sola vez. `task_not_owned` (T12) se muestra con su código y la exportación manual;
`permission_denied`, `provider_disabled`, `preview_not_found` y `course_not_found` tienen mensaje
propio. No hay flujo OAuth, no se guarda ningún token y el cliente sólo normaliza campos
documentados (un `access_token` en una respuesta se descarta). Las notas borrador se envían desde el
libro de notas con su propia confirmación (`POST .../classroom/grades`, fuera de este panel).

**Montaje.** El panel se renderiza en `/app/f7` desde `src/f1/F1App.tsx` con la sesión de personal
ya autenticada (`<ClassroomPanel session={session} />`). El shell no restaura la sesión al recargar:
igual que en el resto de los espacios, hay que volver a entrar.
