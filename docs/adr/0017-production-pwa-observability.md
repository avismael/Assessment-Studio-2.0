# ADR-017: PWA, observabilidad y Classroom limitado en F7

**Estado:** aceptado el 29 de noviembre de 2026 para F7. No autoriza producción ni datos reales.

F7 prepara la operación: aplicación instalable, salud y métricas, respaldo verificado, carga reproducible y un contrato de Classroom que no promete lo que no puede cumplir.

## Classroom (INT-01, T12)

- El adaptador se entrega **deshabilitado por defecto**. Existe la interfaz, los estados, la vista previa y la exportación manual; no hay credenciales OAuth en el repositorio ni llamadas externas en pruebas.
- T12 se cumple explícitamente: si la tarea pertenece a otro proyecto OAuth, el servidor responde un error claro con la alternativa de exportación manual y **nunca** intenta modificar tareas ajenas.
- Publicar enlace y notas borrador requiere credenciales del proyecto, aprobación institucional y un piloto; queda como pendiente documentado, no simulado.

## PWA

- El service worker cachea sólo el app shell y recursos estáticos versionados. Nunca cachea respuestas de API con datos de examen, credenciales, PIN ni NIE.
- La cola de respuestas sigue en IndexedDB bajo las reglas de F2; la PWA no agrega una segunda cola.
- El modo offline informa que el servidor decide el plazo y que la entrega fuera de plazo no se acepta.

## Observabilidad

- `/health` es liveness sin dependencias; `/ready` verifica la base y responde 503 cuando no está lista.
- `/metrics` expone contadores acotados en formato Prometheus: solicitudes por método y estado, latencia acumulada, conexiones WebSocket activas, jobs fallidos y errores. Sin etiquetas por usuario, tenant, NIE ni ruta con identificadores.
- Los logs son estructurados con `request_id`, método, ruta normalizada, estado y duración; nunca incluyen cuerpos, contraseñas, tokens, PIN ni respuestas.

## Carga y restauración

- El script de carga genera usuarios sintéticos y mide p50/p95, errores y duración. En este entorno se mide 50; 100 y 350 exigen staging autorizado y quedan como pendientes con el comando exacto.
- No se publican números no medidos. Los resultados se registran con fecha, entorno y comando.
- El respaldo usa `pg_dump` y la restauración se verifica en una base aislada comparando conteos y hashes de tablas clave; el runbook incluye reconciliación y qué hacer si la base no responde.

## Fuera de F7

Publicación en producción, credenciales reales de Classroom, OAuth con datos reales, pilotos con estudiantes y cualquier promesa de disponibilidad sin medición.
