# Phase 7: PWA, observability, Classroom contract and operations
Branch: `feat/phase-7-production`, baseline `6201ca8`; one local phase merge after preview and acceptance.
Runners: pytest/Ruff on PostgreSQL; TypeScript/Oxlint/Vite/Playwright; shell for backup and restore.

## Specs
- S1: "Classroom limitado, PWA, health avanzado, carga y restauración; documentación de privacidad y runbook." Gate: "T12 y pruebas 50/100/350, restauración real en staging, autorización antes de producción."
- S2 (INT-01): "Classroom: publicar enlace y notas borrador | OAuth, vista previa, IDs confirmados, manejo de permisos" and T12: "tarea de otro proyecto OAuth | error claro y exportación alternativa."
- S3: PWA instalable con app shell offline que nunca guarda datos de examen ni credenciales.
- S4: health avanzado (`/health`, `/ready`), métricas sin PII y logs con correlation id.
- S5: carga reproducible a 50, 100 y 350 usuarios sintéticos con resultados reales, sin inventar números.
- S6: respaldo y restauración probados en un entorno aislado, con runbook.

## Contract decisions (ADR-017)
- Classroom se entrega como **adaptador deshabilitado por defecto**: interfaz, estados, vista previa, manejo de T12 y exportación manual. Sin credenciales OAuth en el repositorio y sin llamadas externas en pruebas. El piloto real exige autorización institucional y credenciales del proyecto, y queda documentado como pendiente, no simulado.
- T12: si la tarea pertenece a otro proyecto OAuth, la API responde un error claro y ofrece la exportación manual; nunca intenta modificar tareas de otros proyectos.
- La PWA cachea sólo el app shell y recursos estáticos. Cualquier respuesta con datos de examen, credenciales o PIN queda fuera del caché del service worker; la cola de respuestas sigue viviendo en IndexedDB con las reglas de F2.
- Observabilidad: `/health` liveness, `/ready` con verificación de base, `/metrics` en formato Prometheus con contadores acotados (sin etiquetas de usuario ni NIE), logs estructurados con `request_id` y sin respuestas ni datos personales.
- Carga: script reproducible con usuarios sintéticos y resultados reales medidos en local para 50; 100 y 350 requieren staging autorizado y quedan como pendientes explícitos con el comando exacto. No se declaran números no medidos.
- Respaldo: `pg_dump` cifrable por el operador y restauración verificada en una base aislada; el runbook enumera los pasos y la reconciliación posterior.

## Tasks
- [x] T1 · S4 · readiness, métricas Prometheus, logging con correlation id y pruebas; commit `88eb92e`.
- [x] T2 · S2 · adaptador Classroom deshabilitado, T12 y exportación manual; commit `88eb92e`.
- [x] T3 · S3 · PWA: manifest, service worker de app shell, estados offline e instalación; commit `103b0ca`.
- [x] T4 · S5/S6 · script de carga, scripts de respaldo/restauración y evidencia local; commit `88eb92e`.
- [x] T5 · S1 · privacidad, runbook, gates, merge y push; runbook `fb3eb19`.

## Log
### L1 — User request
"estas autorizado para usar todas las herramientas para el desarrollo completo, no me preguntes solo trabaja hasta completar las fases"

F7 scope from `prompts/07-PRODUCTION.md`: "Classroom limitado, PWA, health avanzado, carga y restauración; documentación de privacidad y runbook." Gate: "T12 y pruebas 50/100/350, restauración real en staging, autorización antes de producción."

### L2 — Baseline and decisions
F6 is merged into local and remote `main` at `6201ca8` with 452 backend tests and 167 Playwright tests. Added ADR-017 with the Classroom, PWA cache, observability, load and backup decisions.

### L3 — Verification and acceptance
Two parallel workers delivered the operations backend (`88eb92e`) and the PWA plus Classroom panel (`103b0ca`), with the panel moved into the authenticated shell and the runbook written by the parent (`fb3eb19`). A real 50-student load run produced 954 measured requests, 0 % errors and p50/p95/p99 of 112/272/396 ms, and a real backup/restore round trip reproduced 45 identical table counts and matching row hashes.

Independent verification confirmed the honest failure modes: `/ready` answers 503 in about five seconds against an unreachable database without leaking driver detail; `/metrics` omits storage-derived series instead of reporting a false zero; the access log keeps one five-key JSON line per request with normalized paths; the disabled Classroom adapter never calls a provider, and T12 rejects a foreign task with the manual-export alternative before any call. It also proved in two real browsers that no API response ever enters Cache Storage and that the offline page is served only when offline.

The correction batch fixed the advisories it found: unhandled 500 responses now echo `X-Request-ID` with the documented five-key log line; the Docker command passes `--no-access-log` so the raw uvicorn line with tenant UUIDs disappears; the dead `ClassroomWorkspace` was deleted and the stale mounting note updated; and the runbook now shows the real `restore.sh --target-db ... --dump ...` syntax. The verifier's backend probes were integrated as durable tests.

Gate honesty: the literal F7 gate also names 100/350 load runs, a staging restore and production authorization. None of those were performed; they are recorded as pending with the exact commands, not claimed. Evidence: **503 backend tests** and **189 Playwright tests** in Chromium and Firefox.
