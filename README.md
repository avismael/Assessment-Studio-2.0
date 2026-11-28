# Assessment Studio 2.0

Plataforma independiente de evaluación educativa, diseñada para varias instituciones. No es un producto oficial del MINED ni una copia de su código. F0 incluye una demostración de navegación, temas y salud. La vista previa F1 añade sesiones de personal, instituciones aisladas, grupos, nómina CSV, adecuaciones y un catálogo curricular versionado, siempre con datos sintéticos.

F1 está completada y mergeada localmente en `main`: demo, invitaciones y Compose verificados, con CI hospedada verde. `main` remoto sigue en F0; no se publicó en este cierre. La demo no es producción y no autoriza datos reales.

## Ejecutar F0

Requisitos: Node.js **26.13.0 LTS** con npm **11.20.0**, Python **3.14.8** con uv **0.13.7** y Git. No se requiere Docker, `.env` ni credenciales.

En dos terminales, desde la raíz:

```sh
# Web en http://127.0.0.1:5173/
cd frontend && npm ci --ignore-scripts && npm run dev
```

```sh
# API en http://127.0.0.1:8000/
cd backend && uv sync --locked && uv run --locked uvicorn app.main:app --host 127.0.0.1
```

`curl -fsS http://127.0.0.1:8000/health` devuelve `{"status":"ok"}`. Es una comprobación de vida del proceso, no de disponibilidad de una base de datos.

## Probar la vista previa F1

Seguí la [ruta rápida de la demo](frontend/README.md#ruta-rápida-demo-f1-con-una-base-descartable): PostgreSQL 17 descartable, `alembic upgrade head`, `scripts/seed_demo.py`, API con `AUTH_ORIGIN=http://localhost:5173` y Vite. Abrí **http://localhost:5173/app** y usá la contraseña aleatoria que imprime el seed. La [vista de API](backend/README.md#probar-f1-con-datos-sintéticos) sigue disponible en `/docs`.

Alternativa con Compose: copiá `.env.example` a `.env`, completá `POSTGRES_PASSWORD`, ejecutá `docker compose up --build -d` y `docker compose --profile demo logs seed`; abrí **http://localhost:8080/app**. La base no publica puertos y la migración corre una sola vez. Ver [infraestructura](infrastructure/README.md).

La cuenta `admin@demo.test` ve la pestaña **Invitaciones**: crea un enlace de un solo uso y la persona invitada define su contraseña en `/app/accept#token=…`. El token no se envía al servidor al abrir el enlace.

No uses datos reales. La vista previa no despliega ni publica nada.

## Verificar

| Componente | Comandos desde su directorio |
|---|---|
| [Frontend](frontend/README.md) | `npm run lint`, `npm run typecheck`, `npm run build`, `npm run test:smoke` (requiere instalar navegadores) |
| [Backend](backend/README.md) | `uv run --locked ruff check .`, `uv run --locked ruff format --check .`, `uv run --locked pytest` |
| [CI](.github/workflows/ci.yml) | Repite los checks en Ubuntu 24.04 con PostgreSQL 17 para las pruebas de integración; no despliega. |

Versiones, licencias y generación de SBOM: [ADR de F0](docs/adr/0008-bootstrap-fase-0.md). Estado de la puerta y evidencia pendiente: [ROADMAP](ROADMAP.md).

## Índice
- 01–03: visión, alcance y requisitos con identificadores.
- 04–06: arquitectura, entidades y API; `contracts/` contiene esquemas de ejemplo validables y contrato REST inicial.
- 07–09: navegación, diseño daisyUI y autorización.
- 10–13: motor de evaluación, integridad, IA y analítica.
- 14–16: seguridad, pruebas y despliegue.
- 17–18: historias de usuario y decisiones abiertas.
- `references/`: trazabilidad de lo observado y fuentes oficiales. No incluye capturas con datos personales.

Antes de empezar otra fase, leer [AGENTS.md](AGENTS.md), la documentación técnica y el prompt de esa fase. No usar datos reales en desarrollo. La documentación no autoriza datos de estudiantes ni supervisión con cámara en producción.
