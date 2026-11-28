# Roadmap por puertas de calidad
| Fase | Entregable | Puerta de salida | Estado |
|---|---|---|---|
| F0 | ADR, stack fijo, repositorio, CI, diseño base | decisiones críticas revisadas; build, lint, humo de salud, navegación y tema | Completada |
| F1 | Autenticación, RBAC, instituciones, grupos, currículo mínimo | aislamiento entre dos tenants probado; alta/importación | Completada y mergeada localmente |
| F2 | Autoría, publicación versionada, portal, entrega y nota | recorrido completo sin IA ni cámara; recuperación de red | Implementada en rama; pendiente prueba y merge |
| F3 | Panel en vivo, incidencias técnicas, mensajes y reactivación | reconexión y autorización; supervisión opcional evaluada | Pendiente |
| F4 | Generación y revisión IA, biblioteca curada | JSON validado; aprobación humana; presupuesto y fallback | Pendiente |
| F5 | Papel, QR, versiones, digitación | mismas reglas de nota digital/física; importación repetible | Pendiente |
| F6 | Analítica, libro, períodos, refuerzo | resultados comprobados con fixtures; exportación correcta | Pendiente |
| F7 | Classroom, PWA, observabilidad, despliegue | pruebas de carga, restauración, privacidad y piloto aprobados | Pendiente |

MVP operativo: F0–F2, panel técnico básico de F3 y exportación mínima. Las capacidades avanzadas se agregan sin bloquear el núcleo. No hay fechas ni estimaciones aprobadas. Todas las fases dependen de su puerta anterior; una función no segura permanece deshabilitada.

**Evidencia de F0:** Ruff y pytest (1 prueba); HTTP 200 sobre Uvicorn; Oxlint, TypeScript y build de Vite; 9 checks de Playwright y 6 de regresión de títulos de navegación en Chromium, Firefox y WebKit; `actionlint` y generación de los dos SBOM. WebKit usó bibliotecas de compatibilidad en un directorio temporal sin modificar el sistema. [GitHub Actions](https://github.com/avismael/Assessment-Studio-2.0/actions/runs/45904245945) aprobó frontend y backend en `e131931`. El cierre solo añade documentación.

**Avance de F1:** la migración inicial y la API de sesiones de personal superaron la verificación independiente y la revisión nativa. La corrección de T2 mantiene `/health` disponible cuando la autenticación está mal configurada; la suite de backend pasó 20 pruebas en PostgreSQL. Los flujos académicos y la demo con datos sintéticos siguen pendientes de la puerta de F1.

**T3 en desarrollo:** PostgreSQL valida materias, grupos, estudiantes e inscripciones dentro de la misma institución. La API cubre materias, grupos y nómina CSV con vista previa, confirmación atómica e idempotencia. La nómina fue verificada de forma independiente. Faltan invitaciones y la demo web. La revisión nativa de la migración inicial quedó abierta por transporte del runtime.

**T4 en desarrollo:** las inscripciones guardan tiempo extra y lectura sin diagnóstico, y existe un catálogo curricular versionado y editable por institución con unidades, objetivos e indicadores. La verificación independiente del currículo aprobó la edición y la separación de capas. Faltan la demo web y las invitaciones. Las adecuaciones se aplicarán a intentos reales en F2.

**Cierre de F1:** hay un seed sintético, la CI ejecuta las pruebas de integración contra PostgreSQL 17, la demo web `/app` está verificada contra la API real, las invitaciones funcionan con token de un solo uso y Compose levanta PostgreSQL, migración, API y web. **74 pruebas backend**, **15/15 Playwright en Chromium y Firefox**, E2E real de invitación local y por Compose, y [CI hospedada](https://github.com/avismael/Assessment-Studio-2.0/actions/runs/46180722322) verde. La rama F1 se mergeó localmente en `main` (`9becaa1`); `main` remoto no se publicó en este cierre. La revisión nativa de los commits nuevos sigue sin estar disponible en este runtime.

**F2 completa en su rama `feat/phase-2-exam-engine`, pendiente de tu prueba y del merge local:** T1 banco de preguntas con ocho tipos objetivos, versiones inmutables y claves privadas (`6d5c1d8`); T2 evaluaciones con publicación versionada inmutable, vista previa sin claves y asignaciones (`fb2c32f`); T3 acceso estudiantil con PIN hasheado por inscripción, sesión de intento separada, plazo de servidor con adecuación, autoguardado con revisión, entrega idempotente y recibo (`402c465`); T4 calificación exacta por tipo, revisiones manuales append-only, pendiente/ausente/cero, auditoría saneada, panel y CSV (`2b5ab39`); T5 espacio docente `/app/f2` y portal estudiantil `/app/estudiante` con cola IndexedDB (`716a4ba`, contraste `f599e0c`); T6 semilla sintética F2 (`5973677`). Evidencia: **273 pruebas backend**, **64 Playwright** en Chromium y Firefox, recorrido real en navegador contra una base nueva (acceso, intento, autoguardado, entrega, recibo y calificación 7.58/12.00 → 6.3). Advisories conocidas: recargar `/app/f2` vuelve a pedir el ingreso del personal; la ventana de la asignación queda fija al sembrar; la revisión nativa sigue sin estar disponible en este runtime.
