# Phase 0: bootstrap
Branch: `feat/phase-0-bootstrap` from the initialized local `main` (`4e3ce2a`). Delivery: `feature-branch-chain` locally, with one phase merge after acceptance; no PR or push authorized.
Runners: pytest/Ruff, TypeScript/Oxlint/Vite, Playwright.

## Specs
- S1: “Lee primero los archivos AGENTS.md, README.md, ROADMAP.md y toda la documentación técnica ubicada en docs/.” “Analiza las especificaciones, los contratos, las reglas de negocio y la arquitectura propuesta.”
- S2: “La biblioteca oficial de componentes UI será daisyUI 5, utilizando Tailwind CSS 4, React, TypeScript y Vite.”
- S3: “Utiliza el archivo prompts/00-BOOTSTRAP.md como instrucción principal para comenzar la Fase 0.” Scope verbatim: “Revisar decisiones D01–D12; inicializar workspace greenfield, scaffold frontend y backend mínimo /health, CI, lockfiles, temas daisyUI, README comandos. No instalar servicios avanzados ni datos reales.”
- S4: “No implementes todas las fases simultáneamente. Realiza las pruebas correspondientes antes de declarar completada cada fase.” Gate verbatim: “Build, lint, smoke de salud, navegación y tema; listar versiones resueltas y decisiones pendientes.”
- S5: “Mantén actualizados los documentos ROADMAP.md, CHANGELOG.md y README.md durante todo el desarrollo.” Bootstrap: “Actualiza ROADMAP, CHANGELOG, ADR y README.”
- S6: “cada que termines una fase, has un merge a la main, pero cada fas crea una rama y comitea”

## Tasks
- [x] T1 · S1, S3–S4 · inline: bounded health scaffold, backend lock and smoke · RED 404 → GREEN 200; `24b9536`.
- [x] T2 · S2–S4 · inline: accessible demo shell, light/dark themes, frontend lock and browser smoke · RED 3 → GREEN 9; `89aadb1`.
- [x] T3 · S1, S3–S5 · inline: CI and reproducibility, ADR, decision log and acceptance evidence · `e7bfd79`; hosted CI run `45904245945` passed at `e131931`. Risk: item 5 (CI and dependency locks).
- [x] T4 · S6 · inline: branch `feat/phase-0-bootstrap`; work units committed and F0 ready for the authorized local merge.

## Log
### L1 — User request
Actúa como arquitecto de software e ingeniero Full Stack Senior responsable del desarrollo de Assessment Studio 2.0.

Este es un proyecto completamente nuevo.

Lee primero los archivos AGENTS.md, README.md, ROADMAP.md y toda la documentación técnica ubicada en docs/.

La biblioteca oficial de componentes UI será daisyUI 5, utilizando Tailwind CSS 4, React, TypeScript y Vite.

Analiza las especificaciones, los contratos, las reglas de negocio y la arquitectura propuesta.

Utiliza el archivo prompts/00-BOOTSTRAP.md como instrucción principal para comenzar la Fase 0.

Trabaja de manera incremental, respetando la arquitectura modular, los principios de seguridad, las buenas prácticas de ingeniería de software y los criterios de aceptación establecidos.

No implementes todas las fases simultáneamente. Realiza las pruebas correspondientes antes de declarar completada cada fase.

Mantén actualizados los documentos ROADMAP.md, CHANGELOG.md y README.md durante todo el desarrollo.

Comienza con la Fase 0.

### L2 — Baseline
Read the project documentation and mapped the proposed contracts. The working tree contains the untracked greenfield kit, no commits, and no Git remote. `GET /health` will be process liveness outside `/api/v1`; F1 owns persistence, migrations and dependency readiness. The units run in dependency order; no writer was launched.

### L3 — T1 evidence
Observed 404 with the app scaffold; after adding the health router, pytest passed, Ruff lint and format checks passed, and Uvicorn returned HTTP 200 over loopback. The health response contains only `status: ok`.

### L4 — T2 evidence
Observed three missing-UI failures against the empty frontend. After adding the shell and themes, lint, typecheck and Vite build passed, and Chromium, Firefox and WebKit passed nine Playwright checks. WebKit needed Ubuntu compatibility libraries unpacked into the external scratch copy, with no host changes.

### L5 — T3 local evidence
Both locked runtime versions are published for the intended Ubuntu runner. Actionlint passed, both production SBOMs were generated, and OpenAPI plus the two JSON Schemas validated without contract changes. All 22 daisyUI token comparisons met 4.5:1. The actual GitHub Actions run and the independent verification remain pending.

### L6 — Independent verification and scoped correction
The verifier confirmed the CI and lockfile checks from a fresh offline copy with unchanged locks and found one S4 defect: `/guia/` and `/GUIA` showed the right content but the wrong browser title. Added `frontend/tests/navigation-title.spec.ts` and reproduced the failure before changing the title effect to use the same matching semantics as the router. Lint, typecheck and build passed; six targeted Playwright cases passed across the three configured engines. Independent targeted recheck is pending. Hosted CI was not run; the unborn repository has no remote and delivery slicing requires a choice.

### L7 — Local closure and delivery gate
Independent recheck passed both navigation title tests in Chromium and confirmed the accepted and unknown route titles in Vite dev. Parent actionlint spot check passed. Native review stopped before START with `immutable_review_transport_unsupported`; no candidate consent, authority, or receipt was created and no review mode was changed. More than 400 authored lines, excluding lockfiles, trigger the recorded `ask-on-risk` strategy: choose `stacked-to-main` or `feature-branch-chain` before the first work-unit commit. Hosted CI is unobserved, no remote or publication was configured, and F1 has not started.

### L8 — 2026-11-26 — User delivery decision
cada que termines una fase, has un merge a la main, pero cada fas crea una rama y comitea

The user chose branch-per-phase delivery and a local merge to `main` only after its acceptance gate. Git began without any commits. Created the empty local baseline `4e3ce2a` and continued on `feat/phase-0-bootstrap`; no phase merge, remote configuration, or publication took place.

### L9 — Work-unit commits
Recorded the tested backend in `24b9536`, frontend in `89aadb1`, and CI and docs in `e7bfd79`. `AGENTS.md` now records the phase branch rule. The acceptance evidence remains local; the workflow has not run on a host. No `main` merge has occurred.

### L10 — 2026-11-28 — F0 acceptance
GitHub Actions run `45904245945` completed successfully for the exact published commit `e131931f6efec03c01d8daf9b799c34b6a5d9697`; both backend and frontend jobs passed. The user was given local startup and preview steps and then said “bien continua con la siguiente fase”. This authorizes progression, but is not evidence that the user personally exercised the preview. The local merge adds no product changes beyond the verified commit. The untracked agent skill is not part of F0.
