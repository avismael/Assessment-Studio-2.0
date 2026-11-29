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
- [ ] T1 · S4 · readiness, métricas Prometheus, logging con correlation id y pruebas.
- [ ] T2 · S2 · adaptador Classroom deshabilitado, T12 y exportación manual.
- [ ] T3 · S3 · PWA: manifest, service worker de app shell, estados offline e instalación.
- [ ] T4 · S5/S6 · script de carga, scripts de respaldo/restauración y evidencia local.
- [ ] T5 · S1 · privacidad, runbook, gates, merge y push.

## Log
### L1 — User request
"estas autorizado para usar todas las herramientas para el desarrollo completo, no me preguntes solo trabaja hasta completar las fases"

F7 scope from `prompts/07-PRODUCTION.md`: "Classroom limitado, PWA, health avanzado, carga y restauración; documentación de privacidad y runbook." Gate: "T12 y pruebas 50/100/350, restauración real en staging, autorización antes de producción."

### L2 — Baseline and decisions
F6 is merged into local and remote `main` at `6201ca8` with 452 backend tests and 167 Playwright tests. Added ADR-017 with the Classroom, PWA cache, observability, load and backup decisions.
