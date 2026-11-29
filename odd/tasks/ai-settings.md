# AI settings per tenant
Branch: `feat/ai-settings`, baseline `9b11e9f`; small feature, one local merge after verification.
Runners: pytest/Ruff on PostgreSQL; TypeScript/Oxlint/Vite/Playwright for the UI.

## Specs
- S1: administration needs a place to see and configure the AI behaviour without touching secrets from the browser.
- S2: the effective provider is the institution's choice when set, otherwise the deployment default; `disabled` always wins over an enabled default.
- S3: the daily quota can be lowered or raised per institution within a bounded range, and the screen shows today's usage.
- S4: API keys and OAuth secrets never enter the database, the API or the UI; enabling a real provider stays an operator/backend step.
- S5: only administration reads and writes the settings; every change is audited; other roles get 403 and other tenants 404.

## Contract decisions (ADR-014 addendum)
- New table `ai_settings` stores only `provider` (`disabled|synthetic` or null = inherit) and `daily_job_quota` (null = inherit). No secret columns.
- `GET /tenants/{tid}/ai/settings` returns the tenant choice, the deployment default, the effective values, today's usage and the timeout. `PUT` changes the two fields and writes an audit event.
- Effective provider: tenant choice, else `AI_PROVIDER` from the environment (default `disabled`).
- Effective quota: tenant quota, else `AI_DAILY_JOB_QUOTA` (default 50). Tenant quota is bounded to 0..10000.

## Tasks
- [ ] T1 · backend · migration `0016_ai_settings`, resolution in job creation, GET/PUT settings, audit, tests.
- [ ] T2 · frontend · admin configuration tab in the AI workspace with provider origin, quota, usage and the "keys stay in the backend" explanation; tests.
- [ ] T3 · verification, merge and push.

## Log
### L1 — User request
"como suncionara lo de la IA? habra algun lugan donde configurar?"

### L2 — Baseline
F0–F7 merged into `main` at `9b11e9f` with 503 backend tests and 193 Playwright tests. The AI provider is chosen from `AI_PROVIDER` at process start and there is no screen to inspect or adjust it.
