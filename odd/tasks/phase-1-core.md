# Phase 1: staff, tenants, and academic setup
Branch: `feat/phase-1-core`, baseline `a007b9d`; delivery: one local phase merge after preview and acceptance, with reviewable work units. Forecast: over 400 authored lines.
Runners: pytest/Ruff on real PostgreSQL; TypeScript/Oxlint/Vite and Playwright for the runnable preview.

## Specs
- S1: “bien continua con la siguiente fase”. F1 scope: “Implementar AUTH-01, TEN-01, GRP-01/02, CUR-01: sesiones, RBAC, tenants, nóminas, grupos, currículo mínimo y migraciones.”
- S2: “logout revoca sesión; credencial inválida no revela existencia” (AUTH-01).
- S3: “IDs de otro tenant no devuelven datos” (TEN-01). “Dado admin autorizado, al invitar docente, sólo obtiene permisos del tenant elegido” (US01).
- S4: “preserva ceros de NIE; preview de duplicados; cambios atómicos” (GRP-01). “Dado CSV con duplicados, al previsualizar, se señalan errores sin modificar DB” (US02).
- S5: “duración extra y lectura se aplican a la sesión sin exponer diagnóstico” (GRP-02). Assess F1 backend configuration separately from real exam attempts, which are F2.
- S6: “Catálogo de unidades, objetivos e indicadores editables” and “cada ítem admite referencia curricular y versión” (CUR-01). F1 delivers the versioned catalog; item consumption is F2.
- S7: “T01, T13, tests de sesión y adecuaciones; dos tenants sintéticos aislados.” “tambien ten en cuenta que quiero ver el resultado y probar el desarrollo de cada fase.”

## Tasks
- [x] T1 · S1–S3 · inline: initial Alembic identity and tenant schema, locked dependencies and isolated PostgreSQL tests, commit `d405c4d`. RED/GREEN and independent verification passed; native review approved and acknowledged. Risk: items 1 and 5 (migration and dependencies).
- [ ] T2 · S2–S3 · inline: staff sessions, CSRF, revocation, rate limits and tenant RBAC. Risk: item 2 (security).
- [ ] T3 · S3–S4 · inline: institutional and group flows, then transactional roster import. Risk: items 1 and 2 (persisted data and isolation).
- [ ] T4 · S5–S6 · inline: validated accommodations and versioned curriculum. Risk: items 1 and 2 (persisted data and access).
- [ ] T5 · S7 · inline: Compose and CI, synthetic demo and manual checks before integration. Risk: item 5 (environment and CI).

## Log
### L1 — User request
bien continua con la siguiente fase

### L2 — Scope and baseline
F0 passed hosted CI and was merged locally without a new push. The scoped explorer confirmed there is no product decision blocking the identity migration. The existing OpenAPI is a proposal for later routes; do not change those operations or expose unimplemented endpoints. Use PostgreSQL 17 from the existing local image with disposable state. Baseline Ruff and pytest passed. Preserve the untracked daisyUI skill outside this migration unit.

### L3 — T1 self-verification
With PostgreSQL 17.11, the migration test failed before the revision because only `alembic_version` existed. After the revision, it passed a schema round trip and checked unique identities, scoped memberships, foreign keys, and the session digest length. The actual Alembic CLI generated SQL and passed `upgrade head`, `current`, `downgrade base` and `upgrade head` in a disposable database. Ruff lint and format checks passed; the full backend suite passed (2 tests, no skips). The first revision does not implement login, authorization or tenant APIs.

### L4 — T1 independent verification and commit
Independent verification passed against `a007b9d`: offline locked install, PostgreSQL 17.11, no changes to the F0 health/OpenAPI responses, transactional rollback on failure, repeatable upgrade, and downgrade/re-upgrade. Added the verifier's CLI regression test and fixed the initial migration test to target revision `0001_identity` so later tables do not change its expected set. Parent Ruff lint/format and PostgreSQL suite then passed (3 tests, no skips). Commit `d405c4d`.

### L5 — Native review unavailable
The native committed assessment remained high and selector-bound preflight stopped with `immutable_review_transport_unsupported` before START. No candidate consent, authority, or receipt was created, and review mode was unchanged. Independent functional evidence is complete for T1 only. The next implementation unit is T2 (staff login, sessions, and tenant guards); F1 has no testable UI yet and has not been merged or pushed.

### L6 — T1 native closure and T2 resumption
User granted consent for T1 and requested no merge or push before a runnable F1 demo. The native candidate covered `d405c4d` and the subsequent log-only commit `9038584`. All four lenses completed; the approval was acknowledged and the single-use authority was consumed. Nonblocking advisories do not change T2 scope.

T2 will first pin the API behavior on a disposable PostgreSQL instance: generic login failures, a tenant-bound revocable session, CSRF on browser mutations, rate limits and deny-by-default tenant roles. Files in scope: backend auth code and tests, any supporting additive migration and dependency lock, and the applicable API/phase documentation. A successful read of an institution's authorization context does not grant object access or implement T3 invitations.

### L7 — T2 implementation and verification
The baseline returned 404 for the staff session endpoint and the new integration fixtures had no auth module. The implemented API passed Ruff lint/format, the locked dependency check, and all 16 tests against disposable PostgreSQL 17 after importing the independent regression probes. One TestClient deprecation warning remains. Independent verification passed S2 and the T2 part of S3; T3 invitations are not implemented. The differential health probe matched baseline `9038584` and the proposed business contract is unchanged. The security-sensitive implementation, migration, lock, tests and docs travel together in one local work unit. T2 native review is pending; there is no merge, push, or runnable F1 web demo yet.
