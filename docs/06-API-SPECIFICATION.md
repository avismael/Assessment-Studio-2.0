# API inicial
Base `/api/v1`, JSON, cookies HttpOnly Secure SameSite y protección CSRF en mutaciones web; autorización por tenant derivada de membresía. Portal estudiante usa sesión de intento separada, revocable. OpenAPI en `contracts/openapi.yaml` es un subconjunto de arranque; generar contrato completo en implementación.
| Método y ruta | Propósito |
|---|---|
| POST /auth/login; POST /auth/logout; GET /auth/me | sesión personal |
| GET/POST /tenants/{tenant_id}/groups | gestión grupos |
| POST /tenants/{tenant_id}/groups/{id}/imports | previsualizar / confirmar nómina |
| GET/POST /tenants/{tenant_id}/questions | banco |
| POST /tenants/{tenant_id}/assessments | crear borrador |
| POST /tenants/{tenant_id}/assessments/{id}/publish | snapshot inmutable |
| POST /tenants/{tenant_id}/assignments | publicar acceso por grupo |
| POST /student/access | validar código + identidad + prueba de acceso |
| POST /student/attempts | iniciar o retomar según política |
| GET /student/attempts/{id} | estado, plazo y versión sin claves |
| PUT /student/attempts/{id}/answers/{item_id} | guardar revisión de respuesta |
| POST /student/attempts/{id}/submit | entrega idempotente |
| GET /student/attempts/{id}/receipt | comprobante y resultado permitido |
| POST /student/attempts/{id}/events | lotes de eventos técnicos |
| GET /tenants/{tenant_id}/assignments/{id}/attempts | panel autorizado |
| POST /tenants/{tenant_id}/attempts/{id}/commands | pausa, reanuda, mensaje, nuevo intento |
| POST /tenants/{tenant_id}/answers/{id}/grade | revisión docente con motivo |
| POST /tenants/{tenant_id}/ai/jobs | solicitar generación o sugerencia |
| GET /tenants/{tenant_id}/ai/jobs/{id} | consultar estado |
| GET /tenants/{tenant_id}/assignments/{id}/analytics | métricas |
| GET /tenants/{tenant_id}/groups/{id}/grades | calificaciones |

Errores: 400 formato, 401 sesión ausente, 403 permiso, 404 recurso no visible, 409 conflicto de revisión/estado, 422 validación, 429 cuota, 503 dependencia. Formato `{code,message,request_id,details}` sin PII. Paginación cursor y límites; orden estable. Mutaciones críticas requieren `Idempotency-Key`; misma clave/cuerpo retorna mismo resultado, cuerpo distinto 409. Respuestas usan `expected_revision` y revisión de servidor, sin sobrescritura silenciosa. WS `/ws/v1/assignments/{id}`: autenticación y autorización al conectar y al emitir; `event_id`, `type`, `sequence`, `occurred_at`, `payload`; si falta secuencia, refetch REST. Nunca incluir claves en eventos.
