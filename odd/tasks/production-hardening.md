# Production hardening
Branch: `feat/production-hardening`, baseline `7c1aec6`; one local merge after local validation.
Runners: pytest/Ruff on PostgreSQL; TypeScript/Oxlint/Vite/Playwright; Docker Compose for a local production-mode smoke.

## Specs
- S1: the Compose deployment must proxy the realtime WebSocket, or support mode is dead in production.
- S2: the web tier must send security headers (CSP, HSTS when TLS, nosniff, referrer, permissions policy, frame-ancestors) and never leak the nginx version.
- S3: rate limits must be per real client behind the reverse proxy, never per proxy container.
- S4: a production start must fail fast on unsafe configuration instead of serving with an HTTP origin, missing database, demo camera/evidence flags or a demo seed.
- S5: images run unprivileged where possible, with healthchecks, restart policies, log rotation and resource bounds; the database stays unpublished.
- S6: backups, restore verification, metrics and the runbook are part of the deployment contract.

## Contract decisions (ADR-018)
- Trusted proxies come from `TRUSTED_PROXY_IPS` (comma-separated). Only when the direct peer is listed does the app read the first `X-Forwarded-For` hop; otherwise it keeps the socket peer. This keeps spoofed headers from creating fresh rate-limit buckets.
- Security headers are set both in nginx (authoritative for static assets) and in the API middleware (defense in depth). CSP allows only self-hosted assets plus data: images; `frame-ancestors 'self'` keeps the T14 iframe notice meaningful while blocking third-party framing.
- `APP_ENV=production` requires an `https` `AUTH_ORIGIN`, a `DATABASE_URL`, `CAMERA_ENABLED` and `EVIDENCE_ENABLED` false, and refuses to start otherwise. The demo seed already refuses production.
- The production Compose file is separate (`compose.prod.yaml`): no demo profile, no seed, database unpublished, resource limits, log rotation, restart policies and a backup service with a documented restore command.
- TLS terminates at the operator's reverse proxy or load balancer; the stack serves HTTP inside the private network and documents the required headers.

## Tasks
- [ ] T1 · S1/S3/S4 · nginx WebSocket proxy and headers; trusted-proxy client IP; production configuration guard; tests.
- [ ] T2 · S5/S6 · production Compose, unprivileged web image, healthchecks, limits, backup service; runbook updates.
- [ ] T3 · local production-mode smoke, gates, merge and push.

## Log
### L1 — User request
"prepara la aplicacion para produccion,"

### L2 — Baseline
F0–F7 merged into `main` at `7c1aec6` with 514 backend tests and 209 Playwright tests. The Compose stack from F1 serves HTTP without WebSocket proxying or security headers, rate limits key on the socket peer, and nothing validates a production configuration.
