# Modelo lógico de datos (baseline, no migración ejecutada)
UUID como PK salvo claves compuestas; `tenant_id` obligatorio en recursos institucionales. FKs compuestas `(tenant_id,id)` para evitar asociaciones cruzadas. UTC timestamptz, numeric para puntos. NIE texto, nunca integer. Un usuario puede tener roles en varias instituciones.
```mermaid
erDiagram
 TENANT ||--o{ MEMBERSHIP : includes
 USER ||--o{ MEMBERSHIP : holds
 TENANT ||--o{ GROUP : owns
 GROUP ||--o{ ENROLLMENT : contains
 STUDENT ||--o{ ENROLLMENT : joins
 TENANT ||--o{ STUDENT : owns
 ASSESSMENT ||--o{ EXAM_VERSION : publishes
 EXAM_VERSION ||--o{ VERSION_ITEM : contains
 QUESTION ||--o{ QUESTION_VERSION : versions
 QUESTION_VERSION ||--o{ VERSION_ITEM : references
 EXAM_VERSION ||--o{ ASSIGNMENT : assigned
 GROUP ||--o{ ASSIGNMENT : receives
 ASSIGNMENT ||--o{ ATTEMPT : permits
 STUDENT ||--o{ ATTEMPT : takes
 ATTEMPT ||--o{ ATTEMPT_ITEM : selects
 ATTEMPT_ITEM ||--o| ANSWER : has
 ATTEMPT ||--o{ INCIDENT : records
 ANSWER ||--o{ GRADE_REVISION : assessed
```
| Entidad | Campos / restricciones clave |
|---|---|
| tenants | slug unique, name, status, timezone |
| users, memberships | email_normalized unique, password_hash nullable, status; unique tenant/user/role |
| groups, students, enrollments | year/grade/section/subject, student_external_id string unique por tenant; grupo+estudiante unique, accommodation JSONB validado |
| subjects, curriculum_versions, indicators | código, nivel, unidad, fuente, version, vigencia, indicador |
| questions, question_versions | tipo, stem, body JSONB, answer_key JSONB privado, rubric JSONB, points numeric, bloom, difficulty, version unique por question |
| assessments, exam_versions | owner, name, version number, status, blueprint JSONB, feedback_policy, immutable published_at |
| version_items | question_version_id, position, pool, max_points, equivalence_group; unique exam_version/position |
| assignments | group_id, exam_version_id, code unique por tenant, starts_at, ends_at, duration, max_attempts, policy JSONB |
| attempts | student_id, assignment_id, attempt_no, status, started_at, deadline_at, completed_at, last_seen_at, version; unique assignment/student/attempt_no |
| attempt_items | selected question_version, frozen order/options, slot, replacement lineage; unique attempt/slot vigente |
| answers | attempt_item_id unique, response JSONB, revision, updated_at, server_received_at |
| grade_revisions | answer_id, points, source, rationale, reviewer_id, status, created_at; historial append-only |
| incidents, messages | attempt, kind, severity, event_uuid unique por attempt, occurred_at, received_at, resolution |
| media_assets | object_key, kind, checksum, bytes, license, alt, metadata, approval_status, expires_at |
| evidence | incident_id, media_asset_id, retention_deadline, access restricted; optional only |
| manual_grades, grade_policies | group/student, points/max, category/period, version, actor |
| ai_jobs | provider/model, template_version, status, token/cost metadata, sanitized inputs/outputs retention |
| audit_events, outbox | actor, action, target, result, correlation_id, sanitized metadata, timestamp; outbox delivery status |
| idempotency_records | scoped actor/attempt + operation + key, request_hash, result_ref, expiry |

Indexes: tenant+status, assignments+window, attempts+assignment+status, attempts+last_seen, incidents+attempt+received_at, audit+tenant+created_at. Use transacciones y locks al iniciar/entregar, FK y check points >=0, max_points >0; validar puntos <= máximo en servicio. RLS como defensa adicional tras pruebas (no sustituye autorización). No almacenar secretos/keys en respuestas serializadas al estudiante. Borrado/retención por categoría, no cascada indiscriminada de notas oficiales.
