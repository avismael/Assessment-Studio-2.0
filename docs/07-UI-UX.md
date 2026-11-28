# UX y mapa de navegación
| Ruta | Usuario | Contenido / acciones |
|---|---|---|
| /login | personal | correo, contraseña, Google opcional, recuperación |
| /app | docente | resumen, acciones recientes, próximos exámenes |
| /app/groups | docente | lista, búsqueda, importación, adecuaciones |
| /app/questions | docente | filtros por materia/unidad/Bloom, editor por tipo |
| /app/assessments/:id | docente | pestañas Preguntas, Configuración, Grupos, Compartir; preview y publicación |
| /app/live/:id | supervisor | estados, último contacto, incidencias, mensajes; detalle de sesión |
| /app/review/:id | docente | respuestas pendientes, rúbrica, sugerencia IA, confirmar |
| /app/grades | docente | libro por grupo/período, notas manuales y exportación |
| /app/analytics/:id | docente | acierto, distractores, n, repaso |
| /app/library | docente/curador | explorar, proponer, aprobar, licencias |
| /app/admin | administrador | instituciones, roles, auditoría, salud |
| /app/direction | dirección | agregados autorizados, sin edición |
| /take | estudiante | código, identificación, autenticación, prueba de equipo |
| /take/:attempt | estudiante | pregunta, progreso, tiempo, navegación permitida, estado de guardado |
| /receipt/:attempt | estudiante | comprobante y feedback autorizado |

Shell: navbar sticky, drawer responsive con iconos Lucide y labels, breadcrumb, selector sol/luna, usuario. En móvil drawer modal accesible; en tablet rail compacto. Autoría: lista de ítems a la izquierda y editor central, preview lateral si hay espacio; en móvil, pestañas. Formularios con ayuda contextual, errores junto al campo y resumen accesible; confirmación de publicación, no de cada guardado.

Player sin menú administrativo: enunciado visible, medios con alt/transcripción, opciones grandes, progreso textual, tiempo visible y avisos no intrusivos; no usar color como única señal. Permitir teclado, zoom y lectores. Bloqueo técnico reversible con mensaje de ayuda y alternativa. Estado de red: guardado local, enviando, confirmado, conflicto. No afirmar “entregado” antes del recibo de servidor.

Estados de cada pantalla: loading skeleton, empty con acción, error con reintento, forbidden, offline, éxito; evitar placeholders de métricas reales. Dialog nativo o modal accesible con foco restaurado. Para pérdida de red no se oculta el trabajo. Diseño independiente de las capturas originales.
