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
- [ ] T1 · S2 · migration `0014_hybrid`, variant creation with frozen mappings, sheet codes, print HTML with QR and answer sheet.
- [ ] T2 · S3/S4 · paper entry with idempotency, revisions, grading and audit; sheet state and listing.
- [ ] T3 · S5/S6 · iframe notice in the student portal; equivalence fixture between variants.
- [ ] T4 · S1/S2 · UI: variants and print view, sheet list, paper entry form; print stylesheet check.
- [ ] T5 · S1 · synthetic demo data, Playwright print and iframe tests, gates, merge and push.

## Log
### L1 — User request
"estas autorizado para usar todas las herramientas para el desarrollo completo, no me preguntes solo trabaja hasta completar las fases"

F5 scope from `prompts/05-HYBRID.md`: "Versiones A/B con blueprint, PDF/Word, QR y digitación por versión; resolver externos sólo si permitidos." Gate: "T10, T14, fixture equivalencia y prueba de impresión."

### L2 — Baseline and decisions
F4 is merged into local and remote `main` at `29a5663` with 389 backend tests and 122 Playwright tests. Added ADR-015 with the variant, print, QR, paper-entry and iframe decisions.
