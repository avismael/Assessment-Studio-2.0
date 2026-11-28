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

El humo usa el build de producción en loopback (puerto 4173). En Ubuntu, si faltan dependencias
del sistema, consultá los requisitos de Playwright antes de instalarlas.
