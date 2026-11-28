# ADR-010: alta institucional e invitaciones de personal en F1

**Estado:** aceptado el 28 de noviembre de 2026 para F1. No autoriza datos reales ni un piloto.

F1 necesita crear instituciones y sumar personal sin introducir un panel de plataforma completo ni envío de correo. La decisión es separar la operación de plataforma de la administración institucional.

## Alta de institución

- Un operador de plataforma con acceso al entorno ejecuta `backend/scripts/create_tenant.py`. El script exige `CREATE_TENANT=1`, rechaza `APP_ENV=production`, crea la institución, su primer usuario administrador y la membresía `admin` en una sola transacción.
- El script imprime una contraseña aleatoria una vez y no la guarda. El operador la entrega por un canal fuera de la aplicación.
- No hay endpoint público de alta de instituciones en F1. Un panel de plataforma con autenticación separada queda para una fase posterior.
- El administrador institucional no puede crear otra institución ni conceder el rol `admin` por la API.

## Invitaciones

- Un administrador institucional crea una invitación mediante `POST /api/v1/tenants/{tenant_id}/invitations` con correo y rol. Los roles invitables son `director`, `teacher`, `supervisor`, `committee` y `curator`; `admin` no es invitables por API.
- La API devuelve un token de un solo uso **una vez**. La base solo guarda su digest SHA-256. No se envía correo en F1; el administrador comparte el token por un canal acordado.
- El token vence a los siete días. La aceptación es pública, exige contraseña de al menos 12 caracteres, limita intentos por origen y responde con un error genérico para token inválido, vencido o ya usado.
- La aceptación crea o reutiliza el usuario por correo normalizado y crea la membresía solo en la institución y rol de la invitación, en una transacción. Una membresía existente o una invitación pendiente duplicada produce `409`.
- La sesión sigue siendo de personal y ligada a una institución; aceptar una invitación no emite una sesión automáticamente. El usuario inicia sesión después.
- Los tokens y contraseñas no se registran. No se usan NIE, datos de estudiantes ni permisos calculados por el navegador.

## Consecuencias

- F1 cubre alta e invitación con datos sintéticos y aislamiento por institución, sin depender de un proveedor de correo.
- La entrega de tokens es manual; automatizarla requiere correo, plantillas y una evaluación de privacidad posterior.
- El borrado de invitaciones, la reemisión y un panel de plataforma quedan fuera de F1.
