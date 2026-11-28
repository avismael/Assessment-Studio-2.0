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
- [x] T2 · S2–S3 · inline: staff sessions, CSRF, revocation, rate limits and tenant RBAC. `5a208d9` + `9900a8f`; independent verification and 20 PostgreSQL tests passed; native approval acknowledged. Risk: items 2 and 3 (security and health startup compatibility).
- [x] T3 · S3–S4 · inline: group/subject migration and API verified; roster CSV preview/confirm implemented and independently verified. Risk: items 1 and 2 (persisted data and isolation).
- [x] T4 · S5–S6 · inline: accommodations verified and hardened; versioned, editable curriculum implemented; full backend suite 47 tests at that point; independent recheck of curriculum edits passed; native review of the new commits is unavailable in this runtime. Risk: items 1 and 2 (persisted data and access).
- [x] T5 · S7 · inline: CI with PostgreSQL and synthetic demo verified (15/15 Chromium and 15/15 Firefox, plus real API E2E). Hosted CI is tracked in T8. Risk: item 5 (environment and CI).
- [x] T6 · S3 · delegated: platform tenant CLI and tenant-scoped staff invitations with one-time hashed token, expiry, acceptance and tests; independently verified. Risk: items 1 and 2 (persisted data, credentials and isolation).
- [x] T7 · S7 · inline: Dockerfiles and Compose with PostgreSQL/API/frontend and a one-shot migration job; built, started and exercised end to end. Risk: item 5 (environment).
- [x] T8 · S7 · inline: pushed the phase branch, hosted [CI run 46180722322](https://github.com/avismael/Assessment-Studio-2.0/actions/runs/46180722322) passed backend and frontend, then merged locally into `main` (`9becaa1`). Remote `main` was not pushed. Risk: item 5 (delivery).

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

### L8 — T2 correction and closure
“ok trabaja el T2 y cunado se finalice procedes con ello”

The authorized published Gentle AI upgrade and Codex sync restored the exact T2 review binding without a review mode change. Three corroborated findings identified one startup regression. The two original focused cases failed at startup before the fix; independent verification confirmed the baseline health contract and fail-closed staff configuration. The test probes were expanded to an invalid port and allowed driver; Ruff and all 20 tests on disposable PostgreSQL passed (existing TestClient deprecation warning). Correction commit `9900a8f` touched only startup, its tests and backend documentation. Native targeted validation approved the corrected commit; exact acknowledgement confirmed authority consumed. Nonblocking observations about per-network quotas, window-reset coverage and connection use during password verification do not reopen T2. F1 remains open, with no merge or push.

### L9 — T3 migration first pass
Incremental scope: add institutional subjects and groups, with a composite subject FK and a unique tenant-scoped subject code; keep the owner linked to identity, with access and assignment checks deferred to the API to preserve independent membership revocation. No roster, group HTTP route, or user interface yet. The PostgreSQL integration test first failed because `0003_academic_groups` was missing; with the revision present it passed cross-tenant rejection, duplicate-code rejection, rollback and preservation of existing identity rows. Ruff and the full suite passed (21 tests on disposable PostgreSQL; existing dependency warning). Independent verification pending.

### L10 — T3 migration independent verification
PostgreSQL 17.11 preserved prior schema and data across upgrade, downgrade, and re-upgrade. A collision during migration rolled back without changing any existing rows. Cross-institution inserts and updates were rejected; the same subject code was allowed across institutions and rejected within one institution. Staff auth, permissions, health, and OpenAPI behavior matched the baseline. Integrated the verifier's row digest and update regression probes; Ruff and the expanded focused test passed again. This is evidence for the schema only, not the F1 acceptance gate.

### L11 — T3 subject and group API
Added `GET/POST /api/v1/tenants/{tenant_id}/subjects` and `GET/POST /api/v1/tenants/{tenant_id}/groups`. The tenant comes from the session; a different path tenant returns 404. Writes require the exact Origin and the session CSRF token. Admin manages subjects; admin and teacher create groups; admin and director list all tenant groups, while a teacher lists only groups they own. Supervisor and committee are denied until resource assignments exist. A foreign subject returns 404, a duplicate subject code 409, and a revoked membership invalidates the session. The focused PostgreSQL tests cover role denials, CSRF, own-group scope, cross-tenant paths and subjects, validation, and revocation; the full backend suite passed 23 tests. Existing OpenAPI proposal routes were not modified. Invitations, roster import, independent verification of this new slice, and the native review of the new commit remain pending.

Independent verification passed the API slice: foreign and unknown tenant/subject identifiers were indistinguishable, rejected writes left row digests unchanged, CSRF was session-bound, roles matched the intended matrix, revocation was tenant-bound, and the logout refactor preserved behavior. It flagged four known limits: membership revocation invalidates only while the membership is absent; group listing caps at 200 without pagination; admin-created groups have no teacher assignment path; and CSRF errors take precedence over role errors. The first three are documented; the fourth exposes no data. The verifier's four boundary probes were added to the suite.

### L12 — T3 roster migration and CSV import
Added migration `0004_roster` for tenant students and group enrollments, with unique NIE per institution and composite foreign keys to groups and students. Added `POST /api/v1/tenants/{tenant_id}/groups/{group_id}/imports?mode=preview|confirm`: UTF-8 `text/csv` with `nie,first_name,last_name`, up to 1000 rows and 1 MiB. Preview never writes and reports per-row errors; confirm with any row error returns 422 before writing. Confirm is a single transaction and idempotent across retries. NIE stays text and `00123` remains exact. Teacher ownership and admin override are enforced; CSRF and Origin are required. The focused tests cover preview, confirm, retry, duplicate rows, leading zeros, CSRF, non-owner denial, admin import, and cross-tenant enrollment constraints. Membership administration and native review of the new commits remain pending.

### L13 — Roster correction
Independent verification found one blocker: confirm echoed corrected names while the upsert only updated the external identifier, so the database kept old names. The upsert now updates first and last names, and the response matches persisted state. Also mapped standard-library CSV field-limit errors to a 422 validation response instead of an unhandled 500. Integrated the verifier's preview/atomicity, cross-tenant, role and persisted-name probes plus the oversized-field regression. The documented header behavior now matches the case-insensitive parser.

### L14 — T4 accommodations
Added `0005_accommodations`, a JSONB `accommodation` column on enrollments defaulting to `{}` with an object-type check. Added enrollment listing and accommodation updates for `extra_time_percent` (0–100) and `read_aloud`; extra fields such as diagnosis are rejected. Admin and the owning teacher can edit; admin and director can read. The migration and API tests cover defaults, persistence, invalid payloads, CSRF, ownership, cross-tenant paths, and downgrade preservation. F1 stores the configuration; applying it to a real attempt is F2. The versioned curriculum, an independent verification of this slice, and native review of the new commits remain pending.

### L16 — T4b versioned curriculum
Added `0006_curriculum` with tenant-scoped versions, units, objectives and indicators, composite parent FKs, unique version per subject and unit code per version, and position/range checks. Added admin-only creation and any-staff read routes for the nested catalog; all writes require Origin and CSRF, and cross-tenant or foreign parent IDs return indistinguishable 404s. The delegated worker observed RED before the revision and API, then 42 tests passed on disposable PostgreSQL with Ruff clean. S6 is delivered as create/read with immutable rows; editing/deleting existing catalog rows and item-to-version references remain outside this F1 slice. Curriculum SQL currently lives in `api.py` because the delegated surface excluded the store; that modularity follow-up, independent verification and native review remain pending.

### L17 — Curriculum edit blocker and layering
The curriculum verifier found one acceptance blocker: CUR-01 says the catalog is editable, but only creation and read existed. Added admin PATCH routes for version label, unit code/name, objective statement and indicator statement, with tenant scope, Origin/CSRF, validation, 404 parity and 409 for duplicate unit codes. Moved all curriculum SQL from `api.py` into `curriculum_store.py`, and made curriculum inputs strict while allowing UUID JSON strings. Added edit, rejection, role and update-isolation tests. Full suite 43 tests on disposable PostgreSQL; commit `e3e08b7`. Bounded independent recheck passed. T5 demo/CI and invitations remain.

### L18 — F1 preview and CI integration
Added `backend/scripts/seed_demo.py`, which creates two synthetic institutions, four staff users, a subject, group, two students with NIE `00123`/`00124`, accommodations and a curriculum sample; it requires `SEED_DEMO=1`, refuses production, prints a random password and never stores it. Manually verified on disposable PostgreSQL 17. Added the backend CI job service for PostgreSQL 17 pinned by digest and `TEST_DATABASE_URL`, so the integration tests run in CI instead of skipping; the workflow passed actionlint. The CI verifier passed with no blockers and added a workflow contract test plus a cross-tenant curriculum list regression (47 backend tests).

### L19 — F1 web demo and real API verification
The delegated frontend worker added `/app` with a memory-only CSRF session, tenant login, groups, CSV roster preview/confirm, accommodation editing and read-only curriculum plus admin label edit. It preserved F0 routes, navigation and theme tests. `npm run lint`, `typecheck` and `build` pass. The committed Playwright suite passes 9/9 in Chromium and 9/9 in Firefox, including the F1 UI-contract tests and a 360px dark-theme check; WebKit is covered by CI. A real end-to-end run against disposable PostgreSQL, the seeded API and Vite on `http://localhost:5173` passed login, groups, roster preview/confirm of NIE `00125`, accommodation save from 25 to 30, curriculum read, and reload-to-login. The demo uses the real API; no password or CSRF token is persisted. Compose, hosted CI evidence and invitations/memberships remain pending; no merge or push.

### L20 — F1 completion decision
The user confirmed the demo login and chose to complete F1 rather than defer its gaps. Added ADR-010: platform tenant creation via a one-command operator CLI, tenant-scoped invitations with a one-time hashed token, seven-day expiry, no email in F1, and no invitation of the `admin` role. Split the remaining work into T6 (invitations/tenant CLI), T7 (Compose) and T8 (hosted CI and local phase merge). The demo remains running for inspection.

### L21 — T6/T7 completion and final F1 evidence
T6 added migration 0007, tenant-scoped invitations, public acceptance and the operator tenant CLI. Independent verification passed 127 API, 21 migration and 49 CLI probes with no blockers. Two advisories were fixed: acceptance now sets a password for an existing active user whose hash is NULL, and an expired pending invitation is replaced on re-invite instead of blocking the same role. The backend suite passed 74 tests on disposable PostgreSQL 17; the session/tenant/acceptance and no-session invariants were rechecked.

T7 added backend and frontend Dockerfiles, an Nginx `/api` proxy, and Compose with PostgreSQL, a one-shot Alembic job, API, web and the `demo` seed profile. `docker compose config` passed; images built; `docker compose up` started healthy db/api/web; login through `http://localhost:8080` returned 200; the full admin-invite → hash-link accept → auto-login flow passed against Compose; the stack and volume were then removed.

UI invitations added an admin-only tab with one-time token and hash link, plus `/app/accept` with 12-character validation, auto-login and no persisted token/password. Playwright passed 15/15 Chromium and 15/15 Firefox, including the 360px dark-theme F1 check. A real local invite E2E passed with a newly created teacher. T8 remains: push authorization, hosted CI evidence and the local phase merge; no push or merge has occurred.

### L22 — F1 acceptance and merge
The user tested the demo and confirmed access. After explicit push authorization, `feat/phase-1-core` was published and hosted CI run 46180722322 completed successfully for head `5c7c332`; both backend and frontend jobs passed. The phase branch was merged locally into `main` with `--no-ff` as `9becaa1`; remote `main` was not published, per the user's choice. The local demo remains at `http://localhost:5173/app` with synthetic data. Native review of the new commits remains unavailable in this runtime; independent verification, local suites, real API E2E, Compose E2E and hosted CI are the acceptance evidence. After the merge, `main` re-ran 74 backend tests and 15/15 Chromium Playwright tests; backend and frontend code are identical to the CI head.
