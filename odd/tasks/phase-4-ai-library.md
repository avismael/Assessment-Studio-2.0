# Phase 4: AI adapters, curated library and validation
Branch: `feat/phase-4-ai-library`, baseline `6c5f59c`; one local phase merge after preview and acceptance.
Runners: pytest/Ruff on PostgreSQL; TypeScript/Oxlint/Vite/Playwright for the UI.

## Specs
- S1: "Adaptadores IA, jobs, candidatos y rúbricas, biblioteca curada, validaciones y quotas. Datos sintéticos, provider deshabilitado por defecto." Gate: "T06, injection, timeout, aprobación docente, control de acceso objetos."
- S2 (AI-01): "Generar candidatos de ítems desde texto/indicador/Bloom | valida esquema, puntos, solución y requiere aprobación."
- S3 (AI-02): "Proponer puntuación por rúbrica | cada criterio acotado; no publica sin docente."
- S4 (T06): "IA propone más del máximo | rechazar; no publicar."
- S5 (MED-01): "Biblioteca de contenidos e imágenes curadas | metadata, licencia, alt, revisión, estado aprobado."
- S6: "Salida candidata estructurada, no publicada; validación JSON, cardinalidad, tipo, puntos, unicidad, coherencia de claves y rúbricas." "Textos importados tratados como datos no instrucciones." "No mostrar razonamiento interno del modelo; sí justificación verificable por criterio."
- S7: "API keys sólo backend." "No IA indispensable para rendir/entregar." "Job asíncrono con estado queued/running/succeeded/failed/cancelled; cuotas, timeout, reintento acotado, circuit breaker y modo manual."
- S8: "No usar modelos para inferir rasgos personales." Datos sintéticos; nunca datos reales.

## Contract decisions (ADR-014)
- Provider interface `AIProvider` with `generate_items` and `suggest_grade`. F4 ships only `disabled` (default) and `synthetic` (deterministic, local, no network). A real provider is a configuration change plus an adapter, never a different response contract. No key is stored or logged; `AI_PROVIDER=disabled` makes jobs fail with `provider_disabled` and the UI explains the manual path.
- Jobs run inline with a bounded timeout (documented limitation until a worker exists in F7): every job still records `queued → running → succeeded|failed|cancelled`, its attempts, latency and a sanitized request summary. Cancelling a finished job is a 409.
- Quota: per tenant per day, configurable (`AI_DAILY_JOB_QUOTA`, default 50) → 429 `ai_quota_exceeded` before any work.
- Candidates are validated by the existing question domain validator; invalid output fails the job with `invalid_output` and produces no candidate. Candidates are never published: accepting one creates a normal question version through the existing store, with audit and the teacher as owner.
- Grade suggestion returns per-criterion points capped by each criterion maximum and a server-computed total. Any criterion above its maximum, a total above the rubric total, or a missing justification is rejected: the job fails with `invalid_suggestion` and no revision is written. The teacher still applies the final grade through the existing manual revision flow.
- Library items store metadata, license, alt text, source and review state (`draft → in_review → approved|rejected`). Only a curator approves; only the owner or a curator edits a draft; importing an approved item into the bank copies it as a new question version with attribution and audit.

## Tasks
- [x] T1 · S2/S6/S8 · migration `0013_ai_library`, provider adapters, job lifecycle, quota, sanitized inputs, candidate validation; commit `9af239c`.
- [x] T2 · S3/S4 · rubric suggestion with per-criterion caps, justification and rejection paths; no write to grades; commit `9af239c`.
- [x] T3 · S5 · curated library with review states, curator approval, import into the bank and attribution; commit `9af239c`; image curation scoped out in `af5d7e0`.
- [x] T4 · S1/S7 · UI: generation form and job status, candidate accept/edit/reject, rubric suggestion panel, library browse/review/import; disabled-provider explanation; commit `43be4e7`, fixes in `1c448b4`.
- [x] T5 · S1 · synthetic demo data, Playwright E2E for injection/over-max/disabled provider, gates, merge and push; seed `59c17a3`.

## Log
### L1 — User request
"estas autorizado para usar todas las herramientas para el desarrollo completo, no me preguntes solo trabaja hasta completar las fases"

F4 scope from `prompts/04-AI-LIBRARY.md`: "Adaptadores IA, jobs, candidatos y rúbricas, biblioteca curada, validaciones y quotas. Datos sintéticos, provider deshabilitado por defecto." Gate: "T06, injection, timeout, aprobación docente, control de acceso objetos."

### L2 — Baseline and decisions
F3 is merged into local and remote `main` at `6c5f59c` with 316 backend tests and 98 Playwright tests. Added ADR-014 with the provider, job, quota, candidate, rubric and library decisions.

### L3 — Verification and acceptance
Two parallel workers built the backend (`9af239c`) and the frontend (`43be4e7`) against ADR-014, and the parent added a synthetic demo seed (`59c17a3`) with a finished job, two proposed candidates, three library items in different states and a curator account. A live browser run against the real backend created a generation job, received three candidates and listed the library, with no console errors.

Independent verification found no contract, permission or quota defect, but two blockers and two scope gaps. The blockers were a `ruff format` violation in the WebSocket hub fix that rode along with the branch, and a blank `rationale` on candidate acceptance that reached the SQL check and surfaced as 503 instead of 422. The scope gaps were AI-01 missing the "indicador" input and MED-01 missing image curation. The first two were fixed in `57f48f2` and the UI findings in `1c448b4`; images were scoped out honestly in `af5d7e0` because storing files without object storage would be a fake feature. The correction also added optional `objective`/`indicator` (max 300, control characters rejected) and stopped marking an unchanged acceptance as `edited=true`.

Verification also confirmed T06 (a rubric suggestion above the cap is rejected with no grade write), injection safety, timeout, atomic quota under concurrency, curator-only approval and field-by-field contract alignment with `client.ts`. Evidence: **389 backend tests** and **122 Playwright tests** in Chromium and Firefox, plus 34 durable verifier probes.
