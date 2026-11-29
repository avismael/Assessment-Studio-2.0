# Infraestructura

F1 incluye un `compose.yaml` en la raíz con PostgreSQL 17, una migración Alembic de una sola ejecución, la API y la web servida por Nginx. La base no publica puertos; la web escucha en `${WEB_PORT:-8080}` y la API queda en la red interna. El servicio `seed` usa el perfil `demo` y solo carga datos sintéticos.

La preparación de producción vive en `compose.prod.yaml` (ADR-018): sin servicio `seed`, sin perfil `demo`, base sin puerto publicado, límites de recursos, rotación de logs, políticas de reinicio, healthchecks, web sin privilegios y respaldo programado en el perfil `ops`. Ver [despliegue](../docs/16-DEPLOYMENT.md) y [runbook](../docs/19-RUNBOOK.md).

## Uso local

```sh
cp .env.example .env
# Editá .env y poné un POSTGRES_PASSWORD aleatorio sin caracteres de URL.
docker compose up --build -d
docker compose --profile demo logs seed
```

Abrí `http://localhost:8080/app`. El perfil `demo` imprime una contraseña aleatoria; no la guarda. Para detener:

```sh
docker compose --profile demo down
```

Los volúmenes de PostgreSQL se conservan; usá `down -v` solo sobre una base descartable. No uses datos reales. El despliegue remoto, TLS y Dokploy no están incluidos ni autorizados.

## Producción

```sh
cp .env.production.example /ruta/segura/.env.production   # completá los secretos ahí
docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production config
docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production up -d --build
docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production ps
```

- Servicios: `db` (sin puertos, healthcheck, volumen `pgdata`), `migrate` (`restart: "no"`, corre una vez), `api` (uid 10001, healthcheck en `/health`, `TRUSTED_PROXY_IPS`, `APP_ENV=production`), `web` (`nginxinc/nginx-unprivileged`, uid 101, puerto 8080 interno, publica `${WEB_PORT:-8080}`) y `backup` (perfil `ops`, volcados en el volumen `backups`).
- Red `edge` con subred `172.29.0.0/24`; la web tiene la dirección fija `172.29.0.10` porque la API confía en ese par para leer `X-Forwarded-For`. Si cambiás la subred, cambiá las dos cosas juntas.
- `.env.production` no se versiona: `.gitignore` excluye `.env.*`. Comprobá con `git check-ignore -v .env.production` antes de escribir secretos en el árbol.
- TLS, certificados y DNS son del operador; la pila sirve HTTP en su red privada. El proxy del operador debe enviar `X-Forwarded-Proto: https`, `X-Forwarded-For`, `X-Real-IP` y `Host`, más `Upgrade`/`Connection` en `/ws/`.

```sh
# Respaldo programado (perfil ops)
docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production --profile ops up -d backup

# Restauración en una base destino distinta, en un entorno aislado
docker compose -f compose.prod.yaml --env-file /ruta/segura/.env.production --profile ops \
  run --rm backup bash /scripts/restore.sh --target-db assessment_restore --dump /backups/ARCHIVO.dump
```

Nada de esto despliega ni publica: todo se valida en local y requiere autorización institucional y un entorno del operador.
