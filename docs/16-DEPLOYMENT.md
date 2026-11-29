# Despliegue y operación

F0 se ejecuta en loopback con Node.js, Python y Git, sin Docker ni `.env`; ver [comandos y versiones](../README.md). La CI comprueba los lockfiles y ejecuta el build y el humo sin desplegar. F1 incluye `compose.yaml` con PostgreSQL 17 sin puerto público, un job Alembic de una sola ejecución, API y web Nginx; la semilla sintética usa el perfil `demo`. No es un despliegue remoto ni autoriza datos reales. F3/F4 añadir Redis/worker/almacenamiento según necesidad. `.env.example` sólo nombres y valores de desarrollo no secretos.

La preparación de producción vive en `compose.prod.yaml` (ADR-018, specs S1–S6), independiente del archivo de demo: sin servicio de semilla, sin perfil `demo`, base sin puerto publicado, límites de recursos, rotación de logs, políticas de reinicio, healthchecks y un servicio de respaldo con perfil `ops`. Todo lo de este documento se valida en local; ninguna sección autoriza publicar.

## Preparación del entorno

1. Copiar `.env.production.example` fuera del repositorio y completarlo ahí; `.gitignore` excluye `.env.*`, así que verificá con `git check-ignore -v` antes de escribir nada. Ningún secreto entra en Git ni en una imagen.
2. Valores obligatorios: `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `DATABASE_URL` (driver `postgresql+psycopg`, host `db`), `AUTH_ORIGIN` con `https` y `TRUSTED_PROXY_IPS`.
3. `APP_ENV=production` es una puerta de seguridad: la API no arranca con un origen HTTP, sin `DATABASE_URL` ni con `CAMERA_ENABLED`/`EVIDENCE_ENABLED` activos. Un arranque fallido es el comportamiento correcto, no un error a sortear.
4. Validá la interpolación antes de levantar nada. Cada valor obligatorio usa `${VAR:?}`, así que un secreto ausente falla acá y no a mitad del arranque:

```sh
docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production config
```

## Arranque de producción

```sh
docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production up -d --build
docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production ps
```

Orden efectivo: `db` (healthcheck `pg_isready`) → `migrate` (`alembic upgrade head`, `restart: "no"`, una sola ejecución) → `api` (healthcheck en `/health`) → `web` en `${WEB_PORT:-8080}`. Si `migrate` no termina en 0, la API no arranca.

- El respaldo no se inicia solo: `--profile ops`. Ver [Respaldo y restauración](#respaldo-y-restauración).
- Actualización de versión: `up -d --build`. Compose recrea sólo los servicios cuya definición o imagen cambió; si se recreó `api` y no `web`, nginx conserva en memoria la dirección anterior del contenedor y responde 502, así que después de recrear la API ejecutá `docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production up -d --force-recreate web`.
- Parada: `docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production down`. Los volúmenes `pgdata` y `backups` se conservan; `down -v` sólo sobre una base descartable.
- Ningún puerto de la base, la API ni el respaldo se publica. Sólo `web` escucha fuera del host, detrás del proxy del operador.

## Imagen web sin privilegios

`frontend/Dockerfile` usa `nginxinc/nginx-unprivileged:1.29-alpine`: nginx corre como uid 101 y escucha en `8080` dentro del contenedor, sin `NET_BIND_SERVICE`. El host publica `${WEB_PORT:-8080}:8080`. El fallback de SPA (`try_files … /index.html`) y el healthcheck en `/healthz` se mantienen; el healthcheck de Compose consulta ese mismo endpoint, que no depende del bundle. La imagen se construye y se verifica con `nginx -t` más una prueba HTTP real de cabeceras, caché y proxy.

Si en el futuro esa imagen no estuviera disponible, la alternativa documentada es `nginx:1.29-alpine` con `user: "101:101"` y rutas temporales escribibles en `/tmp`, el mismo puerto y el mismo healthcheck; se registra como compromiso explícito porque el proceso sigue siendo no-root pero la imagen base es privilegiada en origen.

## Cabeceras del proxy del operador

TLS termina en el proxy o balanceador del operador; la pila sirve HTTP en su red privada. El proxy debe enviar:

| Cabecera | Valor | Por qué |
| --- | --- | --- |
| `X-Forwarded-Proto` | `https` | Nginx la propaga a la API. Sin ella la solicitud se ve como HTTP y las cookies `__Host-`/secure no aplican. |
| `X-Forwarded-For` | cadena de saltos | Nginx agrega el cliente; la API sólo la lee si el par directo está en `TRUSTED_PROXY_IPS`. |
| `X-Real-IP` | IP del cliente | Trazabilidad y correlación de logs. |
| `Host` | dominio público | La API compara el `Origin` contra `AUTH_ORIGIN`. |
| `Upgrade` + `Connection: upgrade` | sólo `/ws/` | Sin esto el panel de apoyo (F3) no recibe frames. |

- `TRUSTED_PROXY_IPS` por defecto es `172.29.0.10`, la dirección fija de la web en la red `edge`. Si el balanceador habla directo con la API, agregá su IP a la lista.
- Si hay un salto extra delante de la web, descomentá `set_real_ip_from` con la IP del balanceador en `frontend/nginx.conf`; si no, `$remote_addr` es el balanceador y todos los clientes comparten una sola cubeta de límites (S3).

## TLS

La emisión, renovación y el DNS son del operador. Requisitos: terminación TLS 1.2/1.3, `Strict-Transport-Security` emitido sólo por HTTPS (`max-age=31536000; includeSubDomains`), y redirección 80 → 443 en el borde. `frontend/nginx.conf` incluye un bloque TLS comentado por si nginx termina TLS en lugar del proxy; en ese caso HSTS va ahí, nunca en el servidor HTTP interno.

## Cabeceras de seguridad y caché

Autoritativas en nginx para el contenido estático, y repetidas por la API como defensa en profundidad:

- `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`.
- `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' ws: wss:; font-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'`.
- `server_tokens off`: la respuesta se identifica sólo como `Server: nginx`, sin versión.
- Caché: `/assets/*` inmutable (`max-age=31536000, immutable`, los nombres llevan hash); `index.html`, `sw.js` y `manifest.webmanifest` con `no-cache` para que un despliegue se tome en la próxima carga. `manifest.webmanifest` se sirve como `application/manifest+json`.

## Respaldo y restauración

```sh
# Respaldo programado (perfil ops): un volcado cada BACKUP_INTERVAL_SECONDS (86400 por defecto)
docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production --profile ops up -d backup

# Volcado puntual, sin esperar el ciclo
docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production --profile ops \
  run --rm backup bash /scripts/backup.sh --output-dir /backups

# Copiar fuera del host y cifrar antes de moverlo
docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production \
  run --rm --no-deps -v "$PWD/out:/out" backup bash -c 'cp -p /backups/assessment-*.dump /out/'
```

- Los volcados quedan en el volumen `backups` con formato custom, marca de tiempo y `sha256`. `backup.sh` no cifra: el cifrado at-rest y el traslado fuera del host son del operador (ADR-018). La pila no conoce destino en la nube.
- Restauración: siempre contra una base destino distinta de la de origen y en un entorno aislado; el script se niega si coinciden o si el destino ya existe sin `--recreate`. Ver `docs/19-RUNBOOK.md`.
- Un respaldo sin restauración probada no cuenta. Registrá fecha, comando y resultado, y reconciliá intentos y notas antes de reabrir sesiones.

## Readiness y métricas

- `GET /health` responde 200 sin dependencias; es lo que consulta el healthcheck de Compose.
- `GET /ready` verifica PostgreSQL y devuelve 503 cuando no está disponible: en ese momento no debe entrar tráfico nuevo.
- `GET /metrics` expone contadores acotados (método/estado, latencia, conexiones WebSocket, jobs de IA fallidos, incidencias). No está detrás de `/api/`, así que no se publica: el scrapeo se hace desde la red `edge` (`http://api:8000/metrics`) con el colector del operador, o puntualmente con `docker compose exec`.
- Alertas mínimas: `/ready` en 503, errores por minuto, lag de outbox, conexiones WS y antigüedad del último respaldo.

## Regla: sin datos de demostración

`compose.prod.yaml` no tiene servicio `seed` ni perfil `demo` a propósito. `SEED_DEMO` y `scripts/seed_demo.py` se niegan a correr con `APP_ENV=production`. Si aparecen datos de demostración en un entorno de producción, se detiene el tráfico, se restaura un volcado limpio y se investiga el origen.

## Dokploy y lo que esta fase no autoriza

Dokploy: proyecto independiente, servicios internos sin puertos públicos de DB/Redis/bucket; reverse proxy HTTPS, WebSocket, límites de subida, health/readiness, dominios separados por entorno. No publicar si existen credenciales de demo. CORS/CSRF y cookie domain verificados. Persistencia de volúmenes y backups cifrados fuera del host; restauración probada. Migración con respaldo y rollback de aplicación compatible con esquema; migraciones destructivas por fases. CI: lint, tests, build, scan, migraciones de prueba, imagen etiquetada SHA; promoción manual staging→producción.

Métricas: sesiones activas, errores por minuto, p95 guardado/calificación, lag outbox, conexiones WS, jobs fallidos, storage y backup; trazas con correlation ID, no respuestas ni NIE. Alertas a responsables y runbook de caída: preservar cola, informar, suspender nuevas sesiones si DB indisponible, no penalizar estudiantes, verificar recuperación y reconciliar. Pilotaje en grupo pequeño y revisión de resultados antes de 350 concurrentes.

Publicar en un host real, emitir certificados, configurar DNS, cargas de 100/350 y cualquier piloto con estudiantes requieren autorización institucional y un entorno provisto por el operador.
