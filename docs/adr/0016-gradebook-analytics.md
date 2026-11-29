# ADR-016: libro de notas, indicadores guardados y repaso en F6

**Estado:** aceptado el 29 de noviembre de 2026 para F6. No autoriza datos reales.

F6 agrega libro por período con políticas versionadas, indicadores de ítem y confiabilidad con guardas explícitas, recuperación con precedencia y material de repaso. Nada de esto reescribe notas ya registradas.

## Intento oficial

- La política del intento oficial (`last`, `best`, `selected`) se usa **sólo** para analítica. Nunca modifica una nota almacenada ni una revisión.
- `selected` exige que el docente elija un intento explícito; no se infiere.

## Indicadores (ANA-01, T11)

- Todo indicador informa `n`, respuestas y faltantes. Un indicador sin denominador válido devuelve `null` con un `reason` legible por máquina.
- Acierto dicotómico = correctas / respondidas; parcial = puntos / máximos. Se muestran ambos cuando corresponde, y los distractores cuentan por opción (múltiple puede superar 100 %).
- Discriminación: correlación ítem-total corregida (excluye el ítem), sólo con `n >= 10` y varianza del ítem mayor que cero. No se afirma que una clave esté mal por una discriminación negativa; se marca para revisión.
- Alfa de Cronbach: `K/(K-1)*(1 - sum(var ítems)/var total)`, sólo con `K >= 2`, varianza total mayor que cero y `n >= 20`. En muestras chicas se oculta y se advierte inestabilidad. Nunca se presenta como prueba de validez.
- Dificultad: proporción de acierto (`p`); menor valor = ítem más difícil. El umbral de referencia (por defecto 35 %) marca «difícil» y nunca es un juicio definitivo.

## Libro y políticas

- `grading_policies` por institución y período, con versión y estado `draft|published`. Publicar congela; cambiarla exige versión nueva. Los pesos deben sumar 100.
- Las entradas del libro son evaluación o tarea manual, con categoría, puntos, máximo y estado `absent|pending|confirmed`. La nota definitiva sólo usa confirmadas; pendientes y ausentes se informan aparte y **no** se convierten en cero salvo que la política publicada lo declare.
- Recuperación: la entrada de recuperación referencia la original y aplica la precedencia publicada; ambas quedan almacenadas y auditadas. Nunca se borra la original.

## Repaso

El repaso crea una **evaluación borrador nueva** que referencia las versiones de los ítems difíciles. No se copian claves al cliente, no se publica nada y el docente decide qué reutilizar. La alineación curricular no se afirma sin fuente.

## Fuera de F6

Normativa ministerial sin verificar, analítica entre versiones sin equivalencia, publicación automática de políticas, exportación Word/PDF institucional y cualquier inferencia sobre personas.
