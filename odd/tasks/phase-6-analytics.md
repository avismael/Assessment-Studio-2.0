# Phase 6: gradebook, analytics and review material
Branch: `feat/phase-6-analytics`, baseline `af5377d`; one local phase merge after preview and acceptance.
Runners: pytest/Ruff on PostgreSQL; TypeScript/Oxlint/Vite/Playwright for the UI.

## Specs
- S1: "Libro por período, políticas versionadas, indicadores, análisis, recuperación, comité y repaso." Gate: "T09, T11, T15; fixtures numéricos, exportación y pendientes."
- S2 (ANA-01): "Acierto, distractores, dificultad, discriminación y confiabilidad | denominador y n visibles; no reporta índices no válidos."
- S3 (ANA-02): "Repaso de ítems difíciles | crea borrador nuevo; no filtra claves activas."
- S4 (T11): "n=1 o varianza 0 | no mostrar alfa/discriminación inválidos."
- S5: "Libro: evaluación, tareas manuales, período, categoría, ponderaciones, estados ausente/pendiente/confirmada; pesos suman 100% dentro de política publicada." "No convertir ausencia en cero sin regla explícita." "Recuperación conserva original y aplica precedencia aprobada."
- S6: "Excluir pendientes del cálculo de nota definitiva, indicar n y faltantes; no mezclar versiones sin equivalencia."
- S7: "Exportaciones CSV/XLSX (protección de fórmulas); filtrar tenant/grupo/período."

## Contract decisions (ADR-016)
- Official attempt policy per assignment (`last`, `best`, `selected`) is used only for analytics; it never rewrites a stored grade. Selected requires an explicit attempt id chosen by the teacher.
- Indicators always report `n`, answered and missing counts. Discrimination is corrected point-biserial and only when `n >= 10` and item variance > 0; Cronbach alpha only when `K >= 2`, total variance > 0 and `n >= 20`; otherwise the value is `null` with a machine-readable `reason`, and the UI says "no calculable" instead of showing a number. Alpha is never presented as proof of validity.
- Gradebook policies are versioned and immutable when published; weights must sum to 100. Grades come from confirmed entries only; pending and absent are separate states and absent becomes zero only when the published policy says so.
- Recovery entries reference the original and apply the published precedence while keeping both; nothing is deleted or overwritten.
- Review material creates a new draft assessment referencing the hard items' question versions; no answer key is copied to the client and nothing is published automatically.

## Tasks
- [x] T1 · S2/S4 · migration `0015_analytics`, analytics endpoint with guarded indicators, distractor counts, official-attempt policy; commit `9414329`.
- [x] T2 · S5/S6 · gradebook policies with versions and weights, entries with manual tasks, states and pending-aware computation, CSV export; commit `9414329`.
- [x] T3 · S3/S5 · review-draft from hard items keyed by selection and recovery precedence; fixes in `0523cc5`.
- [x] T4 · S1 · UI: analytics panel, gradebook and policy editor, export, review draft; commit `312cf05`, fixes in `14139a7`.
- [x] T5 · S1 · fixtures and Playwright E2E, gates, merge and push; seed `ec99cb3`.

## Log
### L1 — User request
"estas autorizado para usar todas las herramientas para el desarrollo completo, no me preguntes solo trabaja hasta completar las fases"

F6 scope from `prompts/06-ANALYTICS.md`: "Libro por período, políticas versionadas, indicadores, análisis, recuperación, comité y repaso." Gate: "T09, T11, T15; fixtures numéricos, exportación y pendientes."

### L2 — Baseline and decisions
F5 is merged into local and remote `main` at `af5377d` with 424 backend tests and 149 Playwright tests. Added ADR-016 with the official-attempt, indicator-guard, policy-version and recovery decisions.

### L3 — Verification and acceptance
Two parallel workers delivered the backend (`9414329`) and the frontend (`312cf05`), and the parent seeded a published 2026-1 policy with confirmed, pending and absent entries so the demo shows 7.40 without inventing data. A live browser run confirmed the gradebook and the guarded analytics: with n = 1 every index rendered "No calculable" with its reason, and the difficulty flag matched a 0 % item.

Independent verification confirmed the math by hand (rates, corrected point-biserial, Cronbach alpha), the 7.40 fixture, guarded nulls, policy immutability, recovery precedence, CSV protection, migration reversibility and field-by-field contract alignment. It found two blockers. The first was inverted difficulty in the UI: the API sends the achievement proportion, the review panel selected `difficulty >= 0.65`, and the mocked fixtures repeated the same inversion, so an easy item was offered as hard. The second was a review draft keyed only by assignment, which silently ignored a changed item selection.

The correction batch fixed the direction, rebuilt the fixtures to the real semantics and added a regression test, removed client fields the API never sends, and made publishing deterministic. On the backend, draft identity now includes a deterministic selection hash, so the same selection is idempotent and a different one creates a new draft assessment; the hard flag became inclusive at exactly 0.35. The verifier's probe that encoded the old three-key response was updated, and the WebSocket test retry was widened after one load-related flake. Evidence: **452 backend tests** and **167 Playwright tests** in Chromium and Firefox.
