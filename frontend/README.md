# Frontend

Demo F1 del panel de personal, además de las páginas F0 ya existentes. La demo es una vista
previa con datos sintéticos: no es producción y no debe usarse con información real.

## Ruta rápida: demo F1 con una base descartable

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

   El seed imprime una contraseña aleatoria compartida por las cuentas demo, los dos UUID de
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

5. Abrí **<http://localhost:5173/app>** (no `127.0.0.1`), elegí una institución demo, usá una
   cuenta sintética y la contraseña impresa por el seed.

| Institución | UUID | Slug |
|---|---|---|
| Demo Norte | `00000000-0000-4000-8000-000000000001` | `demo-north` |
| Demo Sur | `00000000-0000-4000-8000-000000000002` | `demo-south` |

El formulario también acepta un UUID manual para otra institución sembrada.

## Por qué `localhost` y no `127.0.0.1`

La API exige `Origin` exacto y la sesión usa la cookie `__Host-staff_session` con `Secure`. En
navegadores, `http://localhost` es un contexto seguro, así que la cookie funciona sin desactivar
`Secure`; `http://127.0.0.1` produce un origen distinto. El proxy de desarrollo reenvía `/api` a
`http://127.0.0.1:8000` sin cambiar el `Origin` del navegador.

## Qué incluye la demo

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

## Límites de esta vista previa

- Solo se muestran las operaciones listadas. Altas de materias, membresías, borrado y publicación
  de currículo quedan fuera de esta UI.
- F1 guarda la configuración de adecuaciones; aplicarlas a un intento corresponde a F2.
- No hay campos de diagnóstico, vigilancia ni sanciones automáticas.
- La interfaz es una vista previa con etiqueta de datos sintéticos; no es una entrega productiva.

## Páginas F0

`/` y `/guia` siguen disponibles con el mismo contenido, navegación “Principal”, títulos y
preferencia de tema claro/oscuro. `/app` agrega la entrada “Demo F1” al menú.

## Portal estudiantil F2

`/app/estudiante` es el portal del estudiante: no usa la sesión de personal ni un selector de
institución. Es una vista de demostración con datos sintéticos.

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
ruta `/app/f2` la conecta el shell; el test la recorre con el formulario de acceso de la demo. No
prueba la API real, las cookies ni la base de datos.

El humo usa el build de producción en loopback (puerto 4173). En Ubuntu, si faltan dependencias
del sistema, consultá los requisitos de Playwright antes de instalarlas.
