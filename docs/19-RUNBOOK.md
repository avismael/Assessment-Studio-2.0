# Runbook operativo

Este runbook describe cómo operar Assessment Studio 2.0 en un entorno autorizado. No autoriza datos reales ni publicación en producción por sí mismo.

## Arranque y comprobaciones

1. Variables de entorno desde el gestor correspondiente; nunca desde el repositorio. `.env.example` sólo lista nombres.
2. `alembic upgrade head` antes de levantar la API. Una migración destructiva va por fases y con respaldo previo.
3. `GET /health` debe responder 200 sin dependencias.
4. `GET /ready` verifica la base; 503 significa que la API no debe recibir tráfico.
5. `GET /metrics` expone contadores acotados: solicitudes por método y estado, latencia, conexiones WebSocket, jobs de IA fallidos e incidencias abiertas. No contiene usuarios, tenants, NIE ni rutas con identificadores.

## Logs

- Una línea JSON por solicitud con `request_id`, método, ruta normalizada, estado y duración.
- Nunca se registran cuerpos, cookies, tokens, PIN, respuestas de estudiantes ni datos personales.
- Para investigar, se correlaciona por `request_id`; no se pide al estudiante que comparta credenciales.

## Respaldo y restauración

1. `backend/scripts/backup.sh` genera un volcado con formato custom y marca de tiempo; el operador lo cifra y lo mueve fuera del host.
2. `backend/scripts/restore.sh --target-db DESTINO --dump ARCHIVO` restaura en una base distinta de la origen; el script se niega si coinciden o si el destino ya existe sin `--recreate`.
3. Verificación: comparar conteos de tablas clave (`tenants`, `attempts`, `gradebook_entries`) y el hash de sus filas entre origen y destino.
4. La restauración se prueba en un entorno aislado antes de cualquier producción y se registra fecha, comando y resultado.
5. Tras una restauración, reconciliar intentos entregados y notas confirmadas antes de reabrir sesiones.

## Incidentes

- **Base indisponible**: `/ready` en 503, suspender nuevas sesiones, informar en la pantalla y no penalizar a los estudiantes. Preservar la cola local; no prometer recuperación no verificada.
- **Error alto por minuto**: revisar `/metrics`, correlacionar con `request_id` y desactivar la función afectada antes de reintentar en masa.
- **Jobs de IA fallidos**: el modo manual sigue disponible; nunca se bloquea rendir, entregar ni calificar por la IA.
- **WebSocket caído**: el panel reconstruye por REST; informar que el estado se recupera al reconectar.
- **Fuga o acceso indebido**: revocar sesiones y membresías, rotar secretos, registrar el incidente, notificar según la política institucional y conservar evidencia mínima.

## Carga

- `backend/scripts/load_test.py --base-url ... --students N` ejecuta el flujo sintético de acceso, intento, autoguardado y entrega, e imprime p50/p95/p99, errores y duración.
- Se mide 50 en local; 100 y 350 requieren staging autorizado. No se publican números no medidos.
- Antes de producción: restaurar respaldo en staging, correr la carga acordada, revisar resultados y obtener autorización institucional.

## Classroom

- Deshabilitado por defecto. Para habilitarlo hacen falta credenciales del proyecto OAuth, autorización institucional, vista previa revisada y confirmación explícita antes de publicar.
- Si la tarea pertenece a otro proyecto, la API responde `task_not_owned` y ofrece la exportación manual; nunca modifica tareas ajenas.

## Privacidad de esta fase

- La PWA cachea sólo el app shell; las respuestas de API, credenciales y PIN nunca entran en el caché del service worker.
- Las métricas y los logs usan etiquetas acotadas y sin identidad.
- Los datos de carga son sintéticos y se generan en una base descartable.
- Retención, acceso y eliminación siguen `docs/14-SECURITY-PRIVACY.md`; este runbook no la reemplaza.
