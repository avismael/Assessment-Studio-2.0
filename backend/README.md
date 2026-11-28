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

Para verificar la migración, asigná `TEST_DATABASE_URL` a un PostgreSQL descartable y corré `uv run --locked pytest`. La prueba crea y elimina su propio esquema; sin esa variable se omite. F1 todavía no ofrece login ni una demo de sus flujos.
