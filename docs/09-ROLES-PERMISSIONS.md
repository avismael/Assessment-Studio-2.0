# RBAC y alcance
Deny by default. R=lectura, W=gestión, A=aprobar, S=supervisar. Todos restringidos a tenant y recursos asignados; el rol no basta por sí solo.
| Acción | Admin institución | Dirección | Docente autor | Supervisor | Comité | Curador | Estudiante |
|---|---|---|---|---|---|---|---|
| Usuarios/grupos | W | R | W propios | R asignados | R mínimo | — | — |
| Exámenes | W metadatos | R resumen | W propios/compartidos | R asignados | R asignados/A | — | R ítem asignado |
| Claves/rúbricas privadas | — | — | R propio | — | R autorizado | — | — |
| Intentos | R estado | R agregado | R propio | S asignados | R resumen | — | W propio |
| Calificaciones | R autorizado | R resultados | W propio | — | A política | — | R propias liberadas |
| Evidencia opcional | — por defecto | — | R si supervisor autorizado | R asignado | — | — | solicitud de acceso |
| Biblioteca | W configuración | — | proponer | — | — | W/A | R adjunto |
| Auditoría | R limitada | R resumen | R propia | R propia | R revisión | R propia | — |

Platform admin separado: alta de tenants y salud técnica; no acceso rutinario a respuestas o fotografías. Acceso excepcional documentado, temporal, trazable y autorizado. No impersonación silenciosa. Revocar membresía invalida sesión/WS; verificar permisos al ejecutar comandos. Coautoría por invitación y alcance explícito. Comité configurable: aprobación de instrumentos sin acceso masivo a datos estudiantiles. Estudiante sólo puede usar sesión emitida para su intento. Autorización server-side por cada recurso y consulta, incluida descarga.
