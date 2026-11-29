# Phase 3: live support, technical incidents, messages and reactivation
Branch: `feat/phase-3-support`, baseline `95381b0`; one local phase merge after preview and acceptance, reviewable work units.
Runners: pytest/Ruff on PostgreSQL; TypeScript/Oxlint/Vite/Playwright for the UI.

## Specs
- S1: "Implementar estado en vivo, WebSocket, heartbeat, visibilidad opcional, mensajes y comandos autorizados. Mantener cámara apagada; sólo diseñar piloto sujeto a aprobación." Gate: "T07–08, revocación WS, red y recuperación; no sanciones automáticas."
- S2 (SUP-02): "Eventos de visibilidad y pantalla completa, mensaje, pausa, reactivación | deduplicación, autorización y registro de motivos."
- S3 (SUP-03): "Detección opcional de presencia local | sin biometría; no sanciona; alternativa equivalente." Implemented as an opt-in local capability/preflight report, never a sanction and never biometric.
- S4 (SUP-04): "Preguntas de repuesto controladas | sólo antes de responder, equivalencia y motivo auditado; nunca por cámara automáticamente."
- S5 (T07): "cámara ausente/permiso denegado | alternativa equivalente; no sanción."
- S6 (T08): "eventos duplicados y WS reconecta | una incidencia lógica, refetch consistente."
- S7: "No transmitir video en vivo de estudiantes; panel muestra estados, no mosaico de cámaras." "Señales no confiables por sí solas; pausa sólo por regla técnica explícita y reversible, sin pérdida de respuesta. No bloquear salida de emergencia."
- S8: "Panel: filtro por grupo/estado, línea de tiempo, resolución de incidencias, mensaje, pausa/reanuda, extensión autorizada y nuevo intento. Cada comando con motivo, idempotencia, permiso y acuse."
- S9: "Revocar membresía invalida sesión/WS; verificar permisos al ejecutar comandos." "WS `/ws/v1/assignments/{id}`: autenticación y autorización al conectar y al emitir; `event_id`, `type`, `sequence`, `occurred_at`, `payload`; si falta secuencia, refetch REST. Nunca incluir claves en eventos."

## Contract decisions (ADR-013)
- Transport: one WebSocket per assignment for staff, in-process hub per worker; state is rebuilt from PostgreSQL on connect and after every gap, so a restart or lost frame forces a REST refetch. Documented limitation: no cross-instance fan-out until Redis is introduced.
- Incidents are logical: `attempt_events` stores raw deduplicated events (`event_uuid` unique per attempt), and `incidents` aggregates by `(attempt, kind)` with `occurrences`, `first_occurred_at`, `last_occurred_at` and one open incident per kind.
- Commands: `pause`, `resume`, `message`, `extend`, `new_attempt`, `replace_item`; every command requires a motive, an `Idempotency-Key`, permission re-check and an audit event. `pause` and `resume` move the server deadline by the paused duration; no answer is ever lost or invalidated.
- Permissions: live panel read for the teacher owner of the assignment, admin, director and supervisor inside the tenant; commands for the teacher owner, admin and supervisor; director is read-only. Every denial is a 403/404 without leaking existence.
- Camera: not used. `camera_unavailable` and `permission_denied` are informational incidents with an equivalent-alternative message; they never block, pause or sanction.

## Tasks
- [ ] T1 · S2–S6 · migration `0012_support`, event ingestion with dedup and incident aggregation, timeline, live snapshot; route registration; backend tests.
- [ ] T2 · S8–S9 · commands with motive, idempotency, audit and deadline effects; spare-item replacement before answering; permission matrix.
- [ ] T3 · S1/S9 · WebSocket hub with auth, per-assignment subscription, revocation on logout/membership revoke, sequence numbers and REST resync.
- [ ] T4 · S5/S7/S8 · student capability preflight and event emission without sanctions; WS client with reconnect and refetch; pause/message surfacing; teacher live panel with filters, timeline and commands.
- [ ] T5 · S1 · synthetic demo data, Playwright E2E with reconnect and duplicate events, hosted CI, acceptance and local merge.

## Log
### L1 — User request
"estas autorizado para usar todas las herramientas para el desarrollo completo, no me preguntes solo trabaja hasta completar las fases"

F3 scope from `prompts/03-PROCTORING.md`: "Implementar estado en vivo, WebSocket, heartbeat, visibilidad opcional, mensajes y comandos autorizados. Mantener cámara apagada; sólo diseñar piloto sujeto a aprobación." Gate: "T07–08, revocación WS, red y recuperación; no sanciones automáticas."

### L2 — Baseline and decisions
F2 is merged into local and remote `main` at `95381b0` with 273 backend tests and 64 Playwright tests. The docs require logical incident deduplication, server-side authorization on every command and on WebSocket emission, motive recording, and a panel that shows states rather than video. Added ADR-013 with the transport, incident, command and permission decisions above.
