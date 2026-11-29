# Changelog
## Sin publicar
- F0: demostración React/TypeScript con navegación y temas daisyUI claro/oscuro; FastAPI con `GET /health`.
- Lockfiles npm y uv, smoke de API y navegador, CI sin despliegue y ADR del alcance, versiones y decisiones pendientes.
- F0 superó los checks de frontend y backend en GitHub Actions y quedó lista para la integración local a `main`.
- F1 en desarrollo: migración inicial PostgreSQL de instituciones, usuarios, membresías y persistencia de sesiones.

- F1: API de login y logout de personal, sesiones revocables con CSRF, y consulta de roles limitada a la institución autenticada.
- F1: `/health` conserva su contrato cuando la configuración de autenticación de personal es inválida.
- F1: base de materias y grupos con restricciones de pertenencia institucional verificadas en PostgreSQL.
- F1: API de materias y grupos con CSRF, alcance por rol y aislamiento entre instituciones. Pruebas de límites de tenant, CSRF y roles agregadas.
- F1: nómina CSV con vista previa sin escritura, confirmación atómica e idempotente, NIE como texto y aislamiento por institución.
- F1: adecuaciones por inscripción (tiempo extra y lectura) sin campos de diagnóstico.
- F1: catálogo curricular versionado y editable por institución con unidades, objetivos e indicadores.
- F1: datos sintéticos para la demo y CI con PostgreSQL 17 para las pruebas de integración.
- F1: demo web `/app` con login, grupos, nómina, adecuaciones y currículo; verificada contra la API real y con pruebas Playwright.
- F1: invitaciones de personal con token de un solo uso, aceptación y auto-login; alta institucional por CLI de operador.
- F1: Compose con PostgreSQL, migración, API y web Nginx, y semilla sintética por perfil `demo`.
- F1 completada: CI hospedada verde y merge local a `main` en `9becaa1`. `main` remoto no se publicó.
- F2: banco de preguntas con ocho tipos objetivos, versiones inmutables y claves de respuesta privadas del docente.
- F2: evaluaciones con publicación versionada inmutable, vista previa sin claves, asignaciones con ventana, duración, intentos y política.
- F2: acceso estudiantil con PIN por inscripción hasheado, sesión de intento separada del personal, plazo de servidor con adecuación, autoguardado con revisión, entrega idempotente por intento y recibo sin claves.
- F2: migración `0010_attempts` y pruebas de concurrencia, acceso y migración verificadas de forma independiente; **227 pruebas backend**.
- F2: calificación exacta de los ocho tipos con `Decimal`, revisiones manuales pendientes/confirmadas append-only, distinción pendiente/ausente/cero, auditoría saneada, panel de estados y CSV con protección de fórmulas; migración `0011_grading`.
- F2: espacio docente `/app/f2` con banco de preguntas, publicación, asignaciones con PIN de un solo uso, panel, revisión y auditoría; portal estudiantil `/app/estudiante` con los ocho tipos, autoguardado con revisión, cola IndexedDB, reconexión y entrega idempotente con recibo sin nota.
- F2: contraste de etiquetas de formulario corregido a WCAG 2.2 AA y barrido axe del portal estudiantil en ambos temas.
- F2: semilla sintética con ocho preguntas, evaluación publicada, asignación `F2DEMO26` con PIN por estudiante y un intento entregado listo para calificar; **273 pruebas backend** y **64 Playwright** en Chromium y Firefox, más un recorrido real en navegador contra una base nueva.
- F2 completada: verificación posterior al merge sobre `main` con **273 pruebas backend** y **64 Playwright**; merge local `d3ff406`. `main` se publicó en `origin` (`95381b0`) y la CI hospedada quedó verde (run 46204188355).
- F3: soporte en vivo con WebSocket por asignación, snapshot REST, eventos técnicos deduplicados, incidencias lógicas, mensajes con acuse y comandos auditados con motivo e idempotencia.
- F3: pausa y reanudación con plazo del servidor, extensión autorizada, nuevo intento y reemplazo de ítem sólo antes de responder; auditoría append-only por comando.
- F3: portal estudiantil con preflight de capacidades sin cámara, emisión de eventos, aviso de pausa sin perder respuestas y bandeja de mensajes.
- F3 completada: **316 pruebas backend** y **98 Playwright** en Chromium y Firefox, verificación independiente con un blocker corregido y merge local `ec26ff6`.
- F4: adaptadores de IA (`disabled` por defecto y `synthetic` determinista), jobs con estados, cuota diaria, timeout y validación estricta de salida.
- F4: candidatos con aceptar/editar/rechazar y creación de la pregunta sólo con aprobación docente; sugerencia de puntuación por criterio acotada por el servidor, sin decidir la nota.
- F4: biblioteca curada con licencia, texto alternativo, revisión de curaduría e importación al banco con atribución.
- F4 completada: **389 pruebas backend** y **122 Playwright**, 34 probes independientes, imagen fuera de alcance documentada en ADR-014.
- F5: versiones A/B con mapeo congelado, impresión lista para PDF con QR y hoja de respuestas separada, y códigos de hoja con asignación de estudiante.
- F5: digitación en papel idempotente por hoja, con la misma regla de nota que el flujo digital, revisiones que conservan la anterior y auditoría por entrada.
- F5: aviso de iframe en el portal (T14) sin intentar escapar del marco.
- F5 completada: **424 pruebas backend** y **149 Playwright**, prueba de impresión con `page.pdf()`.
- F6: libro por período con políticas versionadas, entradas manuales, recuperación con precedencia y estados ausente/pendiente/confirmada.
- F6: analítica con intento oficial, distractores, dificultad, discriminación y alfa que nunca muestran números inválidos y siempre informan n y motivo.
- F6: repaso que crea un borrador nuevo por selección, sin claves y sin publicar; exportación CSV con protección de fórmulas.
- F6 completada: **452 pruebas backend** y **167 Playwright**, matemática verificada a mano.

## 0.1.0 — 2026-11-26
- Baseline documental de proyecto nuevo, daisyUI, monolito modular y contratos iniciales.
- No hay código de producto, instalación probada ni pruebas ejecutadas de la futura aplicación.
