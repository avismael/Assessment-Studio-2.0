# ADR-011: acceso estudiantil, intentos y entrega en F2

**Estado:** aceptado el 28 de noviembre de 2026 para F2. No autoriza datos reales ni producción.

F2 necesita un recorrido completo de evaluación sin cámara, IA ni datos personales reales. La identidad del estudiante y la entrega offline son las decisiones de mayor riesgo.

## Acceso

- El código de asignación identifica una evaluación y su ventana; no autentica por sí solo.
- Cada inscripción recibe un **PIN individual aleatorio de 12 caracteres URL-safe (≥72 bits)** generado por el docente o al asignar el grupo. La base guarda solo su digest SHA-256; el docente puede regenerarlo y verlo una vez, y rotarlo invalida las sesiones de acceso emitidas. El NIE nunca es secreto. El límite de intentos por origen y la rotación compensan la menor longitud frente a un token de 32 bytes.
- El estudiante envía código de asignación, NIE y PIN. El servidor valida membresía, inscripción al grupo, ventana, intentos y vigencia del PIN. Un PIN o NIE inválido devuelve el mismo error genérico.
- Una sesión de intento separada, revocable y ligada al intento se emite como cookie `__Host-student_session` HttpOnly/Secure/SameSite con token opaco hasheado en la base. No se reutiliza la sesión de personal. El estudiante solo puede operar su intento.
- La prueba de equipo es del cliente y no concede acceso; el servidor no confía en ella.

## Ventana, intentos y plazo

- La asignación define `starts_at`, `ends_at`, duración, máximo de intentos y política versionada.
- Iniciar un intento es transaccional y bloquea la inscripción/asignación para verificar horario, intentos y elegibilidad. El orden y las permutaciones se fijan una vez con semilla del servidor; nunca se envía el pool ni las claves.
- `deadline_at = min(inicio + duración ajustada por adecuación aprobada antes de iniciar, ends_at)`. El reloj del cliente no extiende el plazo. La API devuelve el plazo del servidor y el tiempo restante calculado allí.
- Un intento nuevo crea un registro independiente. No se pausa en F2; pausa/reactivación y comandos de supervisor son F3.
- Un intento no iniciado es **ausente**; un intento iniciado sin entregar y fuera de plazo es **expirado**; una respuesta objetiva pendiente de revisión manual es **pendiente**, nunca cero.

## Guardado, entrega y recibo

- El cliente guarda respuestas en IndexedDB antes de navegar, con intento, ítem, revisión, UUID y cuerpo; nunca guarda claves ni credenciales.
- El servidor es la fuente de verdad. Cada respuesta tiene revisión de servidor y `expected_revision`; un conflicto devuelve 409 y no sobrescribe.
- La entrega exige `Idempotency-Key`; la misma clave y cuerpo devuelven el mismo recibo y no duplican nota. Cuerpo distinto con la misma clave devuelve 409.
- Al reconectar se refetchea estado y plazo. No se acepta automáticamente una entrega posterior al deadline; se conserva local y el docente puede revisar una contingencia explícita.
- El recibo contiene intento, hora del servidor, versión publicada y estado. No se muestra “entregado” antes de la respuesta 200 del servidor. No se revelan claves durante la ventana protegida.

## Fuera de F2

Cámara, evidencia, detección de atención, sanciones automáticas, generación IA, impresión y digitación quedan fuera. Las adecuaciones se aplican al plazo del intento cuando ya están configuradas en la inscripción.
