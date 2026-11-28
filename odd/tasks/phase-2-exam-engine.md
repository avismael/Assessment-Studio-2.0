# Phase 2: exam authoring, delivery, and grading
Branch: `feat/phase-2-exam-engine`, baseline `564d94b`; one local phase merge after preview and acceptance, reviewable work units. Forecast: over 400 authored lines.
Runners: pytest/Ruff on PostgreSQL; TypeScript/Oxlint/Vite/Playwright for the UI.

## Specs
- S1: “Implementar QST-01/03, EXM-01/02, RUN-01–04, GRD-01, SUP-01, AUD-01: autoría, publicación, intento, cola, entrega, recibo y nota.” Gate: “T02–05, T09, T15; E2E completo y pruebas por tipo. Sin cámara/IA.”
- S2 (QST-01): “Selección simple/múltiple, V/F, corta, numérica, completar, relacionar, ordenar | fixtures correctos, incorrectos y parciales.”
- S3 (QST-03): “Banco, tags, dificultad, Bloom, puntos, recursos | filtros, validación de tipo, edición sin mutar versiones publicadas.”
- S4 (EXM-01/02): “Borrador, vista previa, publicación inmutable y asignación”; “publicada no se modifica; nueva versión no cambia intentos viejos”; “Código, ventana, duración, intentos, orden y sorteo | servidor valida horario y selecciona ítems una vez.”
- S5 (RUN-01–04): “Identificación, prueba de equipo, acceso por sesión”; “código + NIE no basta”; “Guardado local, sincronización y entrega idempotente”; “recarga/red caída no duplica respuestas ni nota”; “Temporizador de servidor”; “recibo y resultado según configuración”.
- S6 (GRD-01/T09): “Nota objetiva y revisión manual, exportación | no confunde pendiente, ausente, cero; decimal exacto”; T09 “abierta pendiente y ausente → estados distintos de cero.”
- S7 (SUP-01/AUD-01): “Panel de estado y último contacto | distingue desconexión de finalización”; “Auditoría append-only de cambios sensibles | UI no modifica; acceso limitado; no guarda secretos.” T15 “editar nota → revisión anterior intacta, actor/motivo.”
- S8: “No introducir vigilancia oculta, identificación biométrica, inferencias de atención/emoción ni sanciones automáticas por cámara.” No IA en F2. Datos sintéticos.
- S9: “quiero ver el resultado y probar el desarrollo de cada fase.”

## Tasks
- [x] T1 · S2–S3 · question bank with immutable versions and all eight objective types; migration, authoring API and per-type validation; commit `6d5c1d8`; independent verification and bounded recheck passed. Risk: items 1 and 2 (schema, private keys).
- [x] T2 · S4 · assessment drafts, immutable publish snapshot, assignment code/window/attempt policy; commit `fb2c32f`; independent verification passed. Risk: items 1 and 3 (snapshot and contract).
- [x] T3 · S5 · student access PIN/attempt session, server deadline, autosave, offline queue contract, idempotent submit and receipt; commit `402c465`; independent verification passed, ADR-011 PIN amended to 12-character 72-bit PIN with rotation/rate limits. Risk: items 1, 2 and 4 (attempts, credentials, concurrency).
- [ ] T4 · S6–S7 · objective grading per type, pending/absent/zero, grade revisions, append-only audit, basic live status. Risk: items 1, 2 and 6 (official grades and audit).
- [ ] T5 · S9 · author/player/review UI, IndexedDB recovery, accessibility and E2E. Risk: item 3 (contracts and UX).
- [ ] T6 · S1 · CI, synthetic demo, independent verification, hosted CI and local merge. Risk: item 5 (delivery).

## Log
### L1 — User request
ya lo puede ver, prosigue con la siguiente fase

F2 scope from prompts/02-EXAM-ENGINE.md: “Implementar QST-01/03, EXM-01/02, RUN-01–04, GRD-01, SUP-01, AUD-01: autoría, publicación, intento, cola, entrega, recibo y nota.” Gate: “T02–05, T09, T15; E2E completo y pruebas por tipo. Sin cámara/IA.”

### L2 — Baseline and decisions
F1 is complete and merged locally at `564d94b`; remote `main` is still F0 and the F1 demo remains running. The docs define objective question types, immutable published snapshots, server-side deadlines, idempotent delivery, exact decimal grading, append-only grade revisions and a technical live panel. F2 excludes AI, camera, proctoring events and paper digitization. The first safe unit is the tenant-scoped question bank and its immutable versions, before assessments or attempts.

### L3 — Access, attempts and grading decisions
Added ADR-011: assignment code plus per-enrollment hashed PIN, separate revocable attempt session, server deadline, transactional start, immutable item selection, IndexedDB queue, idempotent submit and receipt; no offline acceptance after the deadline. Added ADR-012: exact objective grading, pending/absent/zero distinction, append-only grade revisions and audit events; open questions and AI remain out of F2. T1 (question bank) is delegated and running.

### L4 — T1 question bank acceptance
T1 was committed as `6d5c1d8` with 183 backend tests. The verifier found one blocker: Pydantic coerced `difficulty` from `true`, `"3"` and `3.0`; strict integer validation now rejects them with 422 and no rows. Points are canonicalized to two decimals and exponent/boolean forms are rejected, matching the documented contract. The bounded recheck passed 67/67 probes and the focused API suite; no answer-key leak or permission regression. OpenAPI only adds the question paths; lock and proposed contracts are unchanged. T2 is delegated.

### L5 — T2 assessment publishing acceptance
T2 was committed as `fb2c32f` and independently verified with 87 API and 27 migration probes, no blockers. Published versions and items are immutable at API and trigger level; v1 stays byte-identical after v2. Preview and assignments never expose answer keys. Assignment codes are unique per tenant, validated windows/durations/attempts/policies are in place, and cross-tenant resources return 404. Added verifier regression probes for shared-tenant questions, assignment boundaries, max-points precision and duplicate question versions. Full backend suite 192 tests. T3 remains delegated next: student PIN/access sessions, attempts, autosave, server deadlines, idempotent submit and receipt.

### L6 — T3 attempts acceptance
T3 was committed as `402c465` and independently verified with 23 additional probes. PINs are teacher-owner only, hashed, rotated and rotation revokes issued access sessions; access errors are generic and the student cookie is separate. Start/resume, window/attempt limits, accommodation-capped server deadlines, item ordering, answer revisions/conflicts, per-attempt idempotent submit, body-hash conflicts, expiry with preserved answers, receipt and cross-student/tenant isolation all passed. The verifier flagged the ADR's 32-byte PIN wording; ADR-011 now documents the implemented 12-character 72-bit PIN with rate limiting and rotation. Added its probes as durable tests. Full backend suite 227 tests. Known advisories: the 30-minute access session does not renew for longer exams; submit reads the body in an async route while using blocking SQLAlchemy; `expected_revision` is optional; the proposed OpenAPI still differs from implemented request fields; per-peer rate limits can affect a NAT classroom. T4 grading/audit remains.
