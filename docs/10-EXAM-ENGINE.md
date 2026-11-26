# Motor de evaluación — contrato de dominio
## Estados y transiciones
```mermaid
stateDiagram-v2
 [*] --> active: iniciar autorizado
 active --> paused: pausa autorizada
 paused --> active: reanudar
 active --> submitted: entregar
 active --> expired: plazo
 paused --> expired: plazo según política
 submitted --> under_review: abiertas pendientes
 expired --> under_review: abiertas pendientes
 submitted --> graded: sin pendientes
 expired --> graded: sin pendientes
 under_review --> graded: confirmación docente
 graded --> [*]
```
Conectividad y necesidad de revisión son dimensiones independientes, no estados finales. Anulación excepcional sólo por personal autorizado, con motivo, revisión y mecanismo de apelación; nunca por detector. Nuevo intento crea registro independiente. Plazo y pausas se calculan servidor-side; política debe decir si pausa extiende plazo. No permitir iniciar si venció ventana; deadline=min(inicio+duración ajustada, cierre) salvo adecuación aprobada antes de publicar. Guardar en UTC.

## Snapshot y aleatorización
Publicación congela versiones de ítems, pesos, rúbricas, blueprint y política. Asignación por grupo crea código independiente. Iniciar bajo lock transaccional verifica elegibilidad, horario, intentos; fija orden y permutaciones con semilla servidor. Nunca filtrar pool ni claves al cliente. Reemplazo sólo opcional, sin penalización, antes de respuesta y por motivo autorizado: mismo indicador, tipo, nivel, puntos y dificultad revisada; si no hay equivalente conservar ítem. No sustituir automáticamente por señal de cámara. Versiones A/B por blueprint revisado, no sólo orden distinto.

## Calificación
| Tipo | Regla propuesta (configurable y versionada) |
|---|---|
| Simple / V-F | igualdad de ID canónico; todo o nada |
| Múltiple | exacta por defecto; parcial opcional max(0,(aciertos - distractores marcados)/total correctas), acotado a 1 |
| Corta | trim, Unicode NFC, casefold opcional, aliases explícitos; sin regex arbitrario |
| Numérica | Decimal; tolerancia absoluta configurada; parser seguro de decimal coma/punto y fracción, sin eval; rechazar ambigüedad |
| Completar | proporción de espacios correctos, sin doble conteo |
| Relacionar | pares correctos / pares totales |
| Ordenar | posiciones correctas / n o exacta según regla publicada |
| Abierta / pizarra | rúbrica, docente confirma; IA sólo propuesta de texto |
| Listening / ilustrada | tipo base + multimedia, política de repetición/TTS |

Puntos decimal exactos; redondeo sólo al publicar nota según política institucional; sin notas negativas. Sin respuesta en entrega = 0; no iniciado = ausente; sin confirmar = pendiente, no cero. Nota normalizada = 10 × puntos confirmados / máximo aplicable, no publicar definitiva si quedan pendientes. Registrar cada cambio y revisión. Ejemplo: 27/36 = 7.5. No revelar claves de evaluación activa; práctica sí admite explicación.

## Offline y entrega
Cola IndexedDB con attempt/item/revision/UUID, sin claves ni credenciales; persistir antes de navegar; reintento con backoff y deduplicación. REST devuelve revisión confirmada; conflictos requieren reconciliar, nunca borrar silenciosamente. Al reconectar refetch estado y plazo. Servidor no puede probar cuándo se respondió offline; política piloto: no aceptar automáticamente envíos posteriores al deadline, conservar local y permitir revisión docente explícita de contingencia. Entrega transaccional con idempotencia; recibo contiene ID, hora, versión y estado. No mostrar éxito sin confirmación. Limpiar cola tras confirmación y cierre según retención.

## Papel y externo
Generar layout y clave por `exam_version` + orden de impresión; QR sólo acceso, sin NIE. Hoja de respuestas separada. Digitación registra operador, modalidad y versión; no sobrescribe intento digital sin resolución auditada. Externo: sandbox iframe cuando proveedor permite, sin acceso DOM cross-origin; nota externa no sincronizada salvo API autorizada. No evadir CSP/X-Frame-Options, no prometer bloqueo del sistema operativo.
