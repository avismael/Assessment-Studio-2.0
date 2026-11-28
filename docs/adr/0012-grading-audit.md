# ADR-012: calificación exacta y auditoría en F2

**Estado:** aceptado el 28 de noviembre de 2026 para F2. No autoriza datos reales.

F2 califica únicamente preguntas objetivas (QST-01) y una revisión manual explícita. Las preguntas abiertas con rúbrica y la sugerencia IA son evolución (QST-02/AI-02); aun así, el estado “pendiente” debe existir y no confundirse con ausente o cero.

## Reglas por tipo

| Tipo | Regla F2 |
|---|---|
| simple / V-F | ID canónico exacto; todo o nada. |
| múltiple | igualdad exacta de conjuntos; todo o nada. El crédito parcial configurable queda fuera de F2 porque el esquema de claves de T1 no admite esa opción. |
| corta | trim + NFC; `case_sensitive` de la versión; aliases explícitos; nunca regex arbitrario. |
| numérica | `Decimal`, tolerancia absoluta de la versión; coma o punto y fracción simples; sin `eval`; ambigüedad rechazada. |
| completar | proporción de espacios correctos; cada espacio cuenta una vez. |
| relacionar | pares correctos / pares totales. |
| ordenar | posiciones correctas / n, acotado a 1. La variante todo o nada queda fuera de F2 por la misma limitación del esquema de T1. |
| abierta / pizarra | fuera de F2; se representa como pendiente de revisión manual si existiera. |

Los puntos son `Decimal`; nunca negativos; se acotan a `max_points`. La nota normalizada es `10 × puntos confirmados / máximo aplicable`; el redondeo se aplica solo al publicar. Un intento no iniciado es ausente; una respuesta no confirmada es pendiente; una respuesta incorrecta confirmada es cero.

## Revisión manual y auditoría

- El docente puede crear una revisión de nota con puntos, motivo y actor; la revisión anterior queda intacta. La nota vigente es la última revisión confirmada, nunca una sobrescritura silenciosa.
- Cada cambio de nota y cada comando sensible ejecutado con éxito genera un evento append-only en `audit_events` con actor, acción, objetivo, resultado, correlación y metadatos saneados. Los comandos rechazados (403/404/409/422) no dejan evento en F2. La UI no puede editar ni borrar auditoría; el acceso es limitado por rol/tenant.
- El endpoint de revisión devuelve la revisión vigente por respuesta. El historial completo de revisiones se consulta en la base y su exposición en la UI es evolución posterior.
- El estado pendiente no se publica como nota definitiva. La exportación CSV marca pendientes/ausentes por separado y protege fórmulas de hoja de cálculo.
- No se registran contraseñas, tokens, NIE ni respuestas completas en logs de infraestructura. Los metadatos de auditoría no contienen secretos.

## Fuera de F2

Ponderaciones por período, recuperación, aprobación de comité, IA y analítica avanzada se difieren. F2 deja las revisiones y el audit listos para esas fases sin cambiar el significado de los estados.
