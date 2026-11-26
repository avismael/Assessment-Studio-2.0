# Arquitectura propuesta
Monolito modular, REST + WebSocket, base relacional y almacenamiento privado. Un solo despliegue inicial, separación interna para futuras extracciones.
```mermaid
flowchart TD
  U[Docente / Estudiante / Dirección] -->|HTTPS| P[Reverse proxy]
  P --> W[React + Vite + daisyUI]
  P --> A[FastAPI REST y WebSocket]
  A --> D[(PostgreSQL)]
  A --> R[(Redis opcional F3)]
  A --> S[(Almacenamiento privado F4)]
  R --> J[Worker Celery F4]
  J --> I[Adaptador IA]
  J --> D
  W --> L[(IndexedDB cola local)]
```
- Frontend: React, TS, Router, TanStack Query, Zustand sólo estado UI, React Hook Form/Zod; Dexie para cola; i18next, Lucide, ECharts cuando haya analítica. No guardar credenciales en Zustand/IndexedDB.
- Backend: módulos auth, tenancy, curriculum, groups, questions, assessments, attempts, grading, proctoring, media, ai, analytics, audit, integrations. Cada módulo: router, schemas, service/domain, repository, tests. SQLAlchemy 2, Alembic, Pydantic; operaciones transaccionales.
- Redis para distribución de eventos no autoritativos y jobs; PostgreSQL fuente de verdad. Outbox transaccional para eventos críticos; consumidor idempotente. WebSocket envía estado/eventos, no se usa como único mecanismo de persistencia.
- Media: URLs firmadas de vida breve, bucket privado, validación MIME/tamaño y escaneo; no usar enlaces privados como públicos. MinIO candidato; revisar licencia/distribución y alternativa S3 antes de fijar.
- IA: adaptador independiente DeepSeek/OpenRouter, worker, esquema estricto, reintento acotado, cuota por tenant. No enviar datos de identidad.
- Despliegue: Docker Compose y proxy TLS en Dokploy; local sin dependencia de IA. CI reproduce build con versiones bloqueadas; secretos sólo runtime.

## ADR iniciales
ADR-001 greenfield y daisyUI (confirmado). ADR-002 monolito modular (propuesto). ADR-003 PostgreSQL como verdad (propuesto). ADR-004 cookies seguras y sesión opaca preferidas para web, JWT de corta duración sólo si necesidad demostrada (propuesto, reemplaza JWT genérico). ADR-005 cámara desactivada por defecto (propuesto). ADR-006 no mutar exámenes publicados (propuesto). ADR-007 offline con límites de integridad explícitos (propuesto).
