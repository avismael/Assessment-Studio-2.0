# Product shell: real home, guide inside the app, no demo framing
Branch: `feat/product-shell`, baseline `7e90b10`; one local merge after verification.

## Specs
- S1: no view says "demo", "vista previa", "demostración" or "Fase N". The product speaks as a product.
- S2: `/` is a real home page: purpose, who it is for, the three moments (prepare, apply, review), the six workspaces, privacy commitments and a single entry point.
- S3: the guide lives inside the application at `/app/guia`, reachable from the panel and the shell, not in the public navigation.
- S4: the public navigation is `Inicio` and `Panel`; the theme toggle stays.
- S5: the honest notice about example data remains, without demo/preview wording.
- S6: every existing flow (F1 sections and workspaces F2–F7) keeps working and every spec is updated to the new copy.
- S7: accessibility, keyboard navigation and the existing tests' intent are preserved.

## Decisions
- Routes: `/` home, `/app` panel (login when there is no session), `/app/guia` guide, `/app/f2`–`/app/f7` workspaces unchanged.
- The old public `/guia` disappears; a legacy visit to `/guia` redirects to `/app/guia`.
- Titles: `Panel`, `Guía`, and one per workspace (`Evaluaciones`, `Soporte en vivo`, `Asistente de IA`, `Papel y QR`, `Libro y analítica`, `Classroom`).
- Workspace headers drop the "Fase N · vista previa" badge; the section title and description stay.
- Tenant labels become "Institución Norte" and "Institución Sur"; the word "demo" leaves menus, badges, headings and notices.
- The example-data notice reads: "Este entorno usa datos de ejemplo y no contiene información de estudiantes reales." It stays in the staff shell and the student portal.

## Tasks
- [ ] T1 · home page and navigation.
- [ ] T2 · guide inside the app.
- [ ] T3 · copy cleanup in auth, panel, student portal and workspaces F2–F7.
- [ ] T4 · update every spec and the documentation; full suite.
