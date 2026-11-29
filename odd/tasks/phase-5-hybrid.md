# Phase 5: paper, QR and per-variant digitization
Branch: `feat/phase-5-hybrid`, baseline `29a5663`; one local phase merge after preview and acceptance.
Runners: pytest/Ruff on PostgreSQL; TypeScript/Oxlint/Vite/Playwright for the UI and print.

## Specs
- S1: "Versiones A/B con blueprint, PDF/Word, QR y digitación por versión; resolver externos sólo si permitidos." Gate: "T10, T14, fixture equivalencia y prueba de impresión."
- S2 (HYB-01): "PDF/impresión con QR y hoja de respuestas separada | layout y mapping conservan versión."
- S3 (HYB-02): "Digitación de respuestas en papel | misma regla de nota; corrección auditada."
- S4 (T10): "digitación repetida misma clave | no duplica; modificación auditada."
- S5 (T14): "iframe prohibido | aviso, no intentar evasión."
- S6: "mismas reglas de nota digital/física; importación repetible" y datos sintéticos.

## Contract decisions (ADR-015)
- Variants are frozen mappings: a variant stores the item order and option order derived from a server seed, so printing the same variant twice yields the same layout and the same grading mapping. Variants never mutate a published exam version.
- Printing is a print-ready HTML document with dedicated print CSS and a separate answer-sheet page per sheet code. PDF is produced by the browser print dialog and is proven with Playwright `page.pdf()`; a Word export is out of F5 because there is no safe library and a fake `.docx` would be worse than no export. This deviation is documented in the ADR.
- The QR on each answer sheet encodes a compact, signed-free but non-guessable payload with tenant, assignment, exam version, variant and sheet code. It is a lookup aid, not a credential: entry still requires an authenticated staff session and server-side validation.
- Paper entry reuses the real attempt pipeline: the first entry creates (or resumes) the paper attempt with the variant mapping, writes answers with revisions, grades with the existing objective grader, and records an audit event per entry. Repeating the same `Idempotency-Key` returns the same result; a changed body with the same key is a 409.
- T14: an embedded frame shows a clear notice that the assessment must be opened in its own tab and never tries to escape the frame or detect the parent.

## Tasks
- [x] T1 · S2 · migration `0014_hybrid`, variant creation with frozen mappings, sheet codes, print HTML with QR and answer sheet; commit `96fc3c6`.
- [x] T2 · S3/S4 · paper entry with idempotency, revisions, grading and audit; sheet state, assignment and listing; fixes in `f634ebb`.
- [x] T3 · S5/S6 · iframe notice in the student portal; equivalence fixture between variants; commit `138131f`.
- [x] T4 · S1/S2 · UI: variants and print view, sheet list, assignment, paper entry form; print proof with `page.pdf()`; commit `84500ec`.
- [x] T5 · S1 · Playwright print and iframe tests, gates, merge and push.

## Log
### L1 — User request
"estas autorizado para usar todas las herramientas para el desarrollo completo, no me preguntes solo trabaja hasta completar las fases"

F5 scope from `prompts/05-HYBRID.md`: "Versiones A/B con blueprint, PDF/Word, QR y digitación por versión; resolver externos sólo si permitidos." Gate: "T10, T14, fixture equivalencia y prueba de impresión."

### L2 — Baseline and decisions
F4 is merged into local and remote `main` at `29a5663` with 389 backend tests and 122 Playwright tests. Added ADR-015 with the variant, print, QR, paper-entry and iframe decisions.

### L3 — Verification and acceptance
Two parallel workers delivered the backend (`96fc3c6`) and the frontend (`138131f`). A live run on the demo created variants A and B from the UI and showed the frozen mapping with distinct option orders per variant.

Independent verification found no security, permission or idempotency defect, but three blockers. The print document dropped the body of `matching` and `ordering`, so a printed page showed the instruction without the items; the author tests only used single choice. A sheet created without a student could be printed but never digitized, and no endpoint existed to associate one later. And a new paper test assumed author order while variant order is a deterministic permutation, failing about half the time.

The correction batch rendered every supported question body without touching the answer-sheet layout, added `POST .../paper/sheets/{id}/assign` with audit and group validation, derived the flaky test's expectations from the frozen mapping, let admin and director read variants, print and sheets, and reduced correction noise to answers that actually changed. Paper idempotency became sheet-scoped, so the same key on another sheet is a new entry instead of a confusing 409.

The verifier's probes were integrated as durable tests (`test_f5_verify*.py`, 23 tests) and one of them encoded the superseded "revise every item" behavior, so it was updated to the new contract. A print fixture captured from the real backend plus `page.pdf()` now proves pagination in CI: two answer sheets produce a three-page PDF. Evidence: **424 backend tests** and **149 Playwright tests** in Chromium and Firefox (one Chromium-only print test is skipped in Firefox by design).
