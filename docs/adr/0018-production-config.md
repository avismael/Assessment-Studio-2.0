# ADR-018: configuración de producción y frontera del proxy

**Estado:** aceptado el 29 de noviembre de 2026. Prepara el despliegue; no autoriza publicar ni usar datos reales.

## Proxy y límites

- Los límites de acceso (personal y estudiantil) se calculan por cliente real. `TRUSTED_PROXY_IPS` enumera los proxies autorizados; sólo si el par directo está en esa lista se lee el primer salto de `X-Forwarded-For`. Un encabezado enviado por un cliente cualquiera no crea una cubeta nueva.
- El proxy inverso debe enviar `X-Forwarded-For` y `X-Forwarded-Proto`; la API no confía en esos encabezados fuera de la lista.

## Cabeceras de seguridad

- Nginx es autoritativo para el contenido estático: `Content-Security-Policy`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, `frame-ancestors 'self'`, `Strict-Transport-Security` cuando el operador termina TLS, `server_tokens off`.
- La API repite las cabeceras principales como defensa en profundidad para sus respuestas JSON.
- La CSP permite sólo recursos propios y `data:` para imágenes; el portal conserva su aviso de iframe (T14) y no depende de que un tercero lo embeba.

## Configuración segura

`APP_ENV=production` exige `AUTH_ORIGIN` con `https`, `DATABASE_URL`, `CAMERA_ENABLED=false` y `EVIDENCE_ENABLED=false`; si falta algo, la aplicación no arranca. La semilla de demostración ya se niega en producción. Las cookies `__Host-` exigen HTTPS, así que un origen HTTP es inválido por diseño.

## Despliegue

- `compose.prod.yaml` es independiente del archivo de demo: sin perfil de semilla, base sin puerto público, límites de recursos, rotación de logs, políticas de reinicio, healthchecks y un servicio de respaldo.
- TLS termina en el proxy o balanceador del operador; la pila sirve HTTP en la red privada y documenta las cabeceras necesarias.
- El respaldo se cifra fuera del host y la restauración se prueba en un entorno aislado antes de abrir tráfico.

## Fuera de alcance

Publicar en un host real, emitir certificados, configurar DNS, cargas de 100/350 y cualquier piloto con estudiantes: requieren autorización institucional y un entorno provisto por el operador.
