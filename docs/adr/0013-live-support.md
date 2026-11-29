# ADR-013: soporte en vivo, incidencias y comandos en F3

**Estado:** aceptado el 29 de noviembre de 2026 para F3. No autoriza datos reales ni piloto con cámara.

F3 agrega supervisión proporcional: estado en vivo, incidencias técnicas deduplicadas, mensajes y comandos autorizados. La cámara permanece apagada y no existe evidencia audiovisual, biometría ni inferencia de atención o emoción.

## Transporte

- Un WebSocket por asignación para personal autenticado: `/ws/v1/assignments/{id}`.
- El servidor autentica y autoriza al conectar y antes de emitir; la revocación de sesión o membresía corta la conexión.
- Cada mensaje lleva `event_id`, `type`, `sequence`, `occurred_at` y `payload` saneado; si el cliente detecta un salto de secuencia o reconexión, reconstruye el estado por REST. Un reinicio del proceso fuerza la misma reconstrucción.
- El hub es en proceso. La difusión entre instancias queda fuera de F3 y se reintroducirá con Redis cuando exista más de una réplica.

## Incidencias lógicas

- `attempt_events` guarda eventos técnicos crudos con `event_uuid` único por intento; un reenvío devuelve `duplicate` y no escribe nada.
- `incidents` agrega por `(intento, tipo)` con `occurrences`, primera y última ocurrencia, y una sola incidencia abierta por tipo. La deduplicación es idempotente a nivel de base y `first_occurred_at` es siempre la ocurrencia más temprana, aunque los eventos lleguen desordenados.
- Las incidencias son informativas: no bloquean, no pausan, no califican y no sancionan. La resolución es explícita, con actor y nota.

## Comandos

`pause`, `resume`, `message`, `extend`, `new_attempt` y `replace_item`, todos con motivo obligatorio, `Idempotency-Key`, permiso verificado por recurso y evento de auditoría con actor, móvil y resultado. `pause`/`resume` desplazan el plazo del servidor por el tiempo pausado sin perder respuestas; entregar durante una pausa cierra la pausa y acumula el tiempo pausado, y `resume` solo se acepta sobre un intento activo. `replace_item` sólo se permite cuando el ítem aún no tiene respuesta y registra equivalencia y motivo; nunca se dispara por cámara ni por una señal automática.

## Permisos

Panel en vivo: docente autor de la asignación, administración de la institución, dirección y supervisión dentro del tenant. Comandos: docente autor, administración y supervisión. Dirección es sólo lectura. Toda denegación responde 403 o 404 sin revelar la existencia del recurso.

## Fuera de F3

Video, capturas de pantalla, grabación, biometría, detección de objetos o voz, sanciones automáticas, bloqueo de salida de emergencia y control del sistema operativo. El piloto con cámara requiere evaluación de impacto, autorización institucional, alternativa equivalente y política aprobada.
