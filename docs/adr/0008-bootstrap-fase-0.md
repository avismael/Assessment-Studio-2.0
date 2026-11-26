# ADR-008: base local reproducible para F0

**Estado:** aceptado el 26 de noviembre de 2026 para F0. No autoriza un piloto ni un despliegue.

F0 usa dos procesos locales: React/Vite para la demostración y FastAPI para la operación de salud. Mantiene el monolito modular previsto: FastAPI agrega un router operativo; no se crean módulos de negocio vacíos ni se habilitan servicios adelantados. PostgreSQL, SQLAlchemy y Alembic empiezan en F1.

## Contratos y límites

- `GET /health` es liveness del proceso: HTTP 200, `application/json`, `{"status":"ok"}`; no devuelve versiones, configuración ni datos. Readiness de dependencias y errores de negocio correlacionados quedan para cuando existan dependencias y endpoints reales (OPS-01).
- El OpenAPI generado por FastAPI describe lo ejecutable. [`contracts/openapi.yaml`](../../contracts/openapi.yaml) sigue siendo una propuesta `/api/v1`. No se alteran sus rutas, ni se publica `QuestionCandidate`, que incluye una clave privada. `GradeSuggestion` no reemplaza la validación semántica futura.
- La web no llama a una API de negocio ni guarda credenciales. Solo persiste el tema. No hay datos reales, cámara, IA ni despliegue.

## Versiones y licencias

| Área | Versiones directas y licencias |
|---|---|
| Runtime JS | Node.js 26.13.0 (MIT y avisos de terceros); npm 11.20.0 (Artistic-2.0) |
| UI | React/React DOM 19.3.1 y React Router 8.5.3 (MIT); TypeScript 5.9.3 (Apache-2.0) |
| Build y estilos | Vite 8.4.0, plugin React 6.3.0, Tailwind CSS y plugin Vite 4.3.5, daisyUI 5.8.3 (MIT) |
| Tipos y checks web | Tipos Node 26.6.11, React 19.3.3 y React DOM 19.3.0; Oxlint 1.95.0 (MIT). Playwright 1.65.1 (Apache-2.0); axe 4.14.1 (MPL-2.0, solo pruebas) |
| Runtime Python | Python 3.14.8 (PSF-2.0); uv 0.13.7 (Apache-2.0 o MIT) |
| API y checks | FastAPI 0.165.0, pytest 9.2.0 y Ruff 0.17.6 (MIT); Uvicorn 0.54.0 y HTTPX 0.29.0 (BSD-3-Clause) |

Se fijan dependencias transitivas con `frontend/package-lock.json` y `backend/uv.lock`. Los repositorios npm y PyPI son públicos. La tabla no es una auditoría legal de todas las transitivas.

SBOM CycloneDX de dependencias de producción, a partir de los lockfiles (salida fuera del repositorio):

```sh
(cd frontend && npm sbom --package-lock-only --omit=dev --sbom-format=cyclonedx) > /tmp/assessment-web.cdx.json
(cd backend && uv export --locked --no-dev --format cyclonedx1.5 --preview-features sbom-export) > /tmp/assessment-api.cdx.json
```

## Revisión D01–D12

| ID | Qué decide o deja pendiente F0 |
|---|---|
| D01 | INSE sigue siendo candidato. Antes de datos reales, confirmar institución, responsables y autorización formal. |
| D02 | NIE nunca autentica. Elegir SSO o prueba de acceso individual antes del acceso estudiantil. |
| D03 | Validar ponderaciones, períodos y recuperación con política institucional antes de aplicarlos. |
| D04 | Cámara y evidencia desactivadas. Cualquier piloto requiere evaluación de impacto, autorización y alternativa equivalente; sin biometría. |
| D05 | No aceptar automáticamente entregas offline fuera de plazo. Definir contingencia, revisión y apelación antes de F2. |
| D06 | IA fuera del núcleo. Proveedor y modelo pendientes de evaluación de privacidad, costo y desempeño. |
| D07 | Entorno F0 local, sin Docker. Dokploy, capacidad, almacenamiento y restauración pendientes antes de operación real. |
| D08 | Solo un iframe permitido por el proveedor. Integración pendiente; no evadir restricciones. |
| D09 | Classroom pendiente de OAuth, autorización y reglas de publicación; exportación manual como alternativa. |
| D10 | Paleta base clara/oscura adoptada. Logotipo e identidad institucional pendientes. |
| D11 | Validar retención y eliminación con institución y normativa antes de datos reales; sin fotos por defecto. |
| D12 | Runtimes, dependencias directas, lockfiles y comandos SBOM fijados para F0. Actualizar y revisar juntos. |
