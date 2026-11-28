# Infraestructura

F1 incluye un `compose.yaml` en la raíz con PostgreSQL 17, una migración Alembic de una sola ejecución, la API y la web servida por Nginx. La base no publica puertos; la web escucha en `${WEB_PORT:-8080}` y la API queda en la red interna. El servicio `seed` usa el perfil `demo` y solo carga datos sintéticos.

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
