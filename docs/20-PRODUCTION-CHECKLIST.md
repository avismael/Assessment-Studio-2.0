# Checklist de puesta en producción

Este documento separa lo que **ya está resuelto en el código** de lo que **sólo puede aportar el operador**. Nada de esta lista autoriza por sí mismo usar datos reales ni publicar el servicio.

## 1. Lo que la aplicación ya resuelve

- Autenticación de personal con sesiones revocables, cookies `__Host-` (Secure, HttpOnly, SameSite=strict), CSRF y validación de `Origin`.
- Portal estudiantil con sesión de intento separada, PIN por inscripción hasheado, plazo del servidor y entrega idempotente.
- Aislamiento por institución en cada consulta, con claves foráneas compuestas y pruebas cruzadas entre tenants.
- Límite de acceso por cliente real detrás de un proxy confiable (`TRUSTED_PROXY_IPS`).
- Cabeceras de seguridad en el proxy y en la API, CSP sin recursos externos, `frame-ancestors 'self'`.
- `/health`, `/ready` con base, `/metrics` Prometheus sin identidad y logs con `request_id` normalizado.
- Migraciones versionadas y reversibles; respaldo y restauración probados en un entorno aislado.
- PWA con service worker que no cachea API, credenciales ni PIN.
- IA y Classroom deshabilitados por defecto; sin claves en el repositorio, la base ni la interfaz.
- Semilla de demostración que se niega a correr con `APP_ENV=production`.

## 2. Lo que debe aportar el operador

| Requisito | Por qué no lo puede resolver el repositorio |
|---|---|
| Host y sistema operativo | No hay infraestructura provista ni autorizada |
| Dominio y DNS | Depende de la institución |
| Certificado TLS y terminación | Lo emite el proxy o balanceador del operador |
| Secretos reales (contraseña de base, claves) | Van en el gestor de secretos, nunca en Git |
| Destino de respaldos cifrado fuera del host | Política institucional |
| Entorno de staging | Necesario para cargas 100/350 y restauración previa |
| Autorización institucional y evaluación de impacto | Requisito legal y de privacidad antes de datos reales |
| Aprobación de política de retención | `docs/14-SECURITY-PRIVACY.md` propone; la institución decide |

## 3. Pasos de despliegue

1. Copiar `.env.production.example` a `.env.production` y completar los secretos en el gestor correspondiente. `AUTH_ORIGIN` **debe** ser `https://…`; con HTTP la aplicación no arranca en producción.
2. Verificar la configuración: `docker compose -f compose.prod.yaml config`.
3. Construir y levantar: `docker compose -f compose.prod.yaml build && docker compose -f compose.prod.yaml up -d`.
4. Confirmar que `migrate` terminó correctamente (`docker compose -f compose.prod.yaml ps`).
5. Comprobar salud a través del proxy: `curl -fsS https://<dominio>/health`, `curl -fsS https://<dominio>/ready` y `curl -fsS https://<dominio>/metrics`. El proxy enruta esas tres rutas a la API; `/healthz` es del proceso web.
6. Dar de alta la institución y la primera cuenta administrativa **antes** de abrir tráfico:
   `CREATE_TENANT=1 CREATE_TENANT_IN_PRODUCTION=1 APP_ENV=production DATABASE_URL=… python scripts/create_tenant.py --slug <slug> --name "<nombre>" --admin-email <correo>`.
   La contraseña inicial se imprime una sola vez; el resto del personal se invita desde la aplicación.
7. Configurar el proxy con `X-Forwarded-For`, `X-Forwarded-Proto`, WebSocket en `/ws/` y TLS; declarar esos proxies en `TRUSTED_PROXY_IPS`.
8. Definir el scrape de `/metrics`, la retención de logs y la alerta de `/ready` en 503.
9. Programar el respaldo (`scripts/backup.sh`) hacia el destino cifrado del operador y documentar la restauración.
10. **No** ejecutar el perfil `demo` ni la semilla. No publicar credenciales de demostración.

## 4. Verificación posterior al despliegue

- [ ] `curl -sI https://<dominio>/` muestra `Content-Security-Policy`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy` y `Strict-Transport-Security` (si TLS termina en el proxy).
- [ ] El WebSocket de soporte conecta en `/ws/v1/assignments/<id>` con la cookie de personal.
- [ ] Login de personal funciona y la cookie es `__Host-`, `Secure`, `HttpOnly`, `SameSite=Strict`.
- [ ] Un acceso estudiantil con PIN funciona y el intento respeta el plazo del servidor.
- [ ] Dos instituciones no se ven entre sí (consulta cruzada devuelve 404).
- [ ] `/metrics` responde con etiquetas acotadas y sin identidad.
- [ ] El respaldo se genera y se restaura en una base aislada con conteos y hashes idénticos.
- [ ] La PWA se instala sólo sobre HTTPS y su caché no contiene respuestas de API.
- [ ] La IA y Classroom aparecen deshabilitados y su configuración explica cómo habilitarlos.

## 5. Rollback

1. Volver a la imagen anterior por etiqueta (`docker compose -f compose.prod.yaml up -d api web`).
2. Las migraciones destructivas van por fases; si una versión nueva requiere volver atrás, restaurar el respaldo previo antes de arrancar el código anterior.
3. Verificar `/ready`, reconciliar entregas y notas confirmadas, y recién entonces reabrir sesiones.

## 6. Prohibiciones explícitas

- No usar datos reales sin autorización institucional, evaluación de impacto y política de retención aprobada.
- No activar cámara, micrófono, biometría ni inferencia de atención: `CAMERA_ENABLED` y `EVIDENCE_ENABLED` deben ser `false` en producción.
- No publicar credenciales de demostración ni ejecutar la semilla en el entorno productivo.
- No declarar capacidad para 100/350 usuarios sin medirlo en staging.
