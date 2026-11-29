# Runbook operativo

Este runbook describe cómo operar Assessment Studio 2.0 en un entorno autorizado. No autoriza datos reales ni publicación en producción por sí mismo.

## Arranque y comprobaciones

1. Variables de entorno desde el gestor correspondiente; nunca desde el repositorio. `.env.example` sólo lista nombres.
2. `alembic upgrade head` antes de levantar la API. Una migración destructiva va por fases y con respaldo previo.
3. `GET /health` debe responder 200 sin dependencias.
4. `GET /ready` verifica la base; 503 significa que la API no debe recibir tráfico.
5. `GET /metrics` expone contadores acotados: solicitudes por método y estado, latencia, conexiones WebSocket, jobs de IA fallidos e incidencias abiertas. No contiene usuarios, tenants, NIE ni rutas con identificadores.

## Arranque de producción

1. `.env.production` vive fuera del repositorio (`.gitignore` excluye `.env.*`). Completar `POSTGRES_*`, `DATABASE_URL`, `AUTH_ORIGIN` con `https` y `TRUSTED_PROXY_IPS`; nunca commitearlo ni copiarlo a una imagen.
2. Validar la interpolación antes de tocar contenedores: `docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production config`. Cada valor obligatorio usa `${VAR:?}`, así que falta un secreto y el comando falla.
3. Arrancar: `docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production up -d --build`. Orden: `db` sano → `migrate` en 0 → `api` sano (`/health`) → `web` en `${WEB_PORT:-8080}`.
4. `APP_ENV=production` es una puerta: la API no arranca con origen HTTP, sin `DATABASE_URL` ni con `CAMERA_ENABLED`/`EVIDENCE_ENABLED` activos. Un arranque rechazado se informa como configuración inválida, no se rodea.
5. La web corre como uid 101 (imagen `nginx-unprivileged`) y escucha en 8080 dentro del contenedor; el host publica `${WEB_PORT:-8080}`. Sólo ese puerto sale al host.
6. Después de recrear `api` sin recrear `web`, nginx conserva la dirección anterior y responde 502: `docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production up -d --force-recreate web`.
7. Comprobar el socket: el panel de apoyo (F3) debe conectar a `/ws/v1/assignments/<id>` y recibir frames; si no, revisar `Upgrade`/`Connection` en el proxy del operador y en `frontend/nginx.conf`.
8. Parada: `docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production down`. Los volúmenes `pgdata` y `backups` se conservan; `down -v` sólo sobre una base descartable.

## Readiness, métricas y scrapeo

1. `GET /health` es liveness sin dependencias; es lo que consulta el healthcheck de Compose (`http://127.0.0.1:8000/health` dentro del contenedor).
2. `GET /ready` verifica PostgreSQL y responde 503 cuando no está disponible: dejar de enviar tráfico nuevo mientras dure.
3. `GET /metrics` no se publica (no cuelga de `/api/`). El scrapeo sale de la red interna: `http://api:8000/metrics` desde el colector del operador en la red `edge`, o puntualmente `docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production exec -T api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/metrics').read().decode())"`.
4. Alertas mínimas: `/ready` en 503, errores por minuto, lag de outbox, conexiones WS y antigüedad del último respaldo.

## Sin datos de demostración

`compose.prod.yaml` no tiene servicio `seed` ni perfil `demo`, y `scripts/seed_demo.py` se niega a correr con `APP_ENV=production`. Si aparecen datos de demostración en un entorno de producción se detiene el tráfico, se restaura un volcado limpio y se investiga el origen; no se borran filas sueltas sobre una base con datos reales.


## Logs

- Una línea JSON por solicitud con `request_id`, método, ruta normalizada, estado y duración.
- Nunca se registran cuerpos, cookies, tokens, PIN, respuestas de estudiantes ni datos personales.
- Para investigar, se correlaciona por `request_id`; no se pide al estudiante que comparta credenciales.

## Respaldo y restauración

1. `backend/scripts/backup.sh` genera un volcado con formato custom y marca de tiempo; el operador lo cifra y lo mueve fuera del host.
2. En producción el respaldo programado corre en el servicio `backup` (perfil `ops`), que escribe en el volumen `backups` e imprime tamaño y `sha256`:

   ```sh
   docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production --profile ops up -d backup
   docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production --profile ops \
     run --rm backup bash /scripts/backup.sh --output-dir /backups
   docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production \
     run --rm --no-deps -v "$PWD/out:/out" backup bash -c 'cp -p /backups/assessment-*.dump /out/'
   ```

   El intervalo se ajusta con `BACKUP_INTERVAL_SECONDS` (86400 por defecto). La pila no conoce destino en la nube; el cifrado y el traslado fuera del host son del operador (ADR-018).
3. `backend/scripts/restore.sh --target-db DESTINO --dump ARCHIVO` restaura en una base distinta de la origen; el script se niega si coinciden o si el destino ya existe sin `--recreate`. En producción se ejecuta en el mismo contenedor de respaldo, contra una base aislada:

   ```sh
   docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production --profile ops \
     run --rm backup bash /scripts/restore.sh --target-db assessment_restore --dump /backups/assessment-XXXXXXXXTXXXXXXZ.dump
   ```
4. Verificación: comparar conteos de tablas clave (`tenants`, `attempts`, `gradebook_entries`) y el hash de sus filas entre origen y destino.
5. La restauración se prueba en un entorno aislado antes de cualquier producción y se registra fecha, comando y resultado.
6. Tras una restauración, reconciliar intentos entregados y notas confirmadas antes de reabrir sesiones.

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
