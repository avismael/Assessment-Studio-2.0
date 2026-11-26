# Backend · F0

Con Python 3.14.8 y uv 0.13.7, desde `backend/`:

```sh
uv sync --locked
uv run --locked uvicorn app.main:app --host 127.0.0.1
```

`GET http://127.0.0.1:8000/health` devuelve HTTP 200 y `{"status":"ok"}`. Solo indica que el proceso responde; no verifica PostgreSQL ni dependencias externas. `/openapi.json` describe la API disponible. `contracts/openapi.yaml` conserva la propuesta de negocio, no los endpoints operativos.

Checks: `uv run --locked ruff check .` y `uv run --locked pytest`. En F0 no hay migraciones ni endpoints de negocio.
