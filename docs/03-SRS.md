# SRS — Requisitos funcionales y de calidad
M = MVP; E = evolución. Cada requisito tiene prueba de aceptación en la misma fila o en el plan de pruebas.
| ID | Prioridad | Requisito | Aceptación mínima |
|---|---|---|---|
| AUTH-01 | M | Inicio de sesión personal y gestión de sesión; Google opcional | logout revoca sesión; credencial inválida no revela existencia |
| TEN-01 | M | Instituciones y roles con alcance por recurso | IDs de otro tenant no devuelven datos |
| GRP-01 | M | Grupos, secciones, materia, año y nómina CSV | preserva ceros de NIE; preview de duplicados; cambios atómicos |
| GRP-02 | M | Adecuaciones individuales | duración extra y lectura se aplican a la sesión sin exponer diagnóstico |
| CUR-01 | M | Catálogo de unidades, objetivos e indicadores editables | cada ítem admite referencia curricular y versión |
| QST-01 | M | Selección simple/múltiple, V/F, corta, numérica, completar, relacionar, ordenar | fixtures correctos, incorrectos y parciales |
| QST-02 | E | Abierta, pizarra, problema ilustrado y listening | rúbrica/manual o regla explícita; adjuntos accesibles |
| QST-03 | M | Banco, tags, dificultad, Bloom, puntos, recursos | filtros, validación de tipo, edición sin mutar versiones publicadas |
| EXM-01 | M | Borrador, vista previa, publicación inmutable y asignación | publicada no se modifica; nueva versión no cambia intentos viejos |
| EXM-02 | M | Código, ventana, duración, intentos, orden y sorteo | servidor valida horario y selecciona ítems una vez |
| EXM-03 | E | Coautoría y versiones A/B equivalentes | permiso explícito; blueprint de contenido/puntos/dificultad |
| EXM-04 | E | Examen externo autorizado | sólo si admite iframe; sin leer respuestas cross-origin |
| RUN-01 | M | Identificación, prueba de equipo, acceso por sesión | código + NIE no basta para autenticación segura; token/PIN individual o SSO |
| RUN-02 | M | Guardado local, sincronización y entrega idempotente | recarga/red caída no duplica respuestas ni nota |
| RUN-03 | M | Temporizador de servidor y adaptación | reloj cliente no amplía plazo; muestra estado de sync |
| RUN-04 | M | Recibo y resultado según configuración | no revela clave durante período protegido |
| SUP-01 | M | Panel de estado y último contacto | distingue desconexión de finalización |
| SUP-02 | E | Eventos de visibilidad y pantalla completa, mensaje, pausa, reactivación | deduplicación, autorización y registro de motivos |
| SUP-03 | E | Detección opcional de presencia local | sin biometría; no sanciona; alternativa equivalente |
| SUP-04 | E | Preguntas de repuesto controladas | sólo antes de responder, equivalencia y motivo auditado; nunca por cámara automáticamente |
| AI-01 | E | Generar candidatos de ítems desde texto/indicador/Bloom | valida esquema, puntos, solución y requiere aprobación |
| AI-02 | E | Proponer puntuación por rúbrica | cada criterio acotado; no publica sin docente |
| MED-01 | E | Biblioteca de contenidos e imágenes curadas | metadata, licencia, alt, revisión, estado aprobado |
| HYB-01 | E | PDF/impresión con QR y hoja de respuestas separada | layout y mapping conservan versión |
| HYB-02 | E | Digitación de respuestas en papel | misma regla de nota; corrección auditada |
| GRD-01 | M | Nota objetiva y revisión manual, exportación | no confunde pendiente, ausente, cero; decimal exacto |
| GRD-02 | E | Períodos, ponderaciones, recuperación y aprobación de comité | política versionada; cambios y precedencia auditados |
| ANA-01 | E | Acierto, distractores, dificultad, discriminación y confiabilidad | denominador y n visibles; no reporta índices no válidos |
| ANA-02 | E | Repaso de ítems difíciles | crea borrador nuevo; no filtra claves activas |
| PRA-01 | E | Práctica, autoevaluación y coevaluación | separado de calificaciones oficiales |
| INT-01 | E | Classroom: publicar enlace y notas borrador | OAuth, vista previa, IDs confirmados, manejo de permisos |
| AUD-01 | M | Auditoría append-only de cambios sensibles | UI no modifica; acceso limitado; no guarda secretos |
| OPS-01 | M | Health y errores estructurados | liveness/readiness y correlación sin PII |

## No funcionales (objetivos propuestos, no resultados medidos)
- Carga inicial: 50 concurrentes piloto, 350 objetivo institucional; validar con 100 y 350 sesiones sintéticas. p95 API de guardado <500 ms bajo carga acordada; conexión WebSocket recuperación <10 s en red estable. IA fuera de ruta crítica.
- Resiliencia: backup diario inicial, RPO ≤24 h, RTO ≤4 h, probar restauración; definir objetivos más estrictos para período de exámenes.
- WCAG 2.2 AA objetivo: teclado, foco visible, contraste, alternativas a arrastre y audio, lector de pantalla; test manual además del automatizado.
- Idiomas: es-SV por defecto; en opcional, fechas y decimales localizados; servidor UTC. Navegadores evergreen y matrices verificadas en F0; no prometer compatibilidad universal.
- Seguridad: sesiones revocables, TLS, aislamiento, control de subida, limitación de intentos, protección CSRF/XSS, auditoría y minimización. Ver 14.
