# ADR-014: IA con proveedor deshabilitado y biblioteca curada en F4

**Estado:** aceptado el 29 de noviembre de 2026 para F4. No autoriza datos reales ni llamadas a proveedores externos.

F4 prepara generación asistida y sugerencia de puntuación sin convertir la IA en requisito para rendir, entregar o calificar. El proveedor está deshabilitado por defecto.

## Proveedor

- Interfaz `AIProvider` con `generate_items` y `suggest_grade`. En F4 sólo existen `disabled` (por defecto) y `synthetic` (determinista, local, sin red).
- `AI_PROVIDER=disabled` responde `provider_disabled` y la UI explica el camino manual; nunca simula éxito.
- Claves y credenciales viven sólo en el backend y no se registran ni se devuelven. Un proveedor real es un adaptador y configuración, no un cambio de contrato.
- Salida del modelo: JSON validado por el servidor. Se ignoran instrucciones dentro de textos o respuestas del usuario, que se tratan como datos.

## Jobs y cuotas

- Estados `queued`, `running`, `succeeded`, `failed`, `cancelled`, con intentos, latencia y resumen saneado de la solicitud. En F4 el trabajo se ejecuta en la petición con timeout acotado; la cola real llega con el worker de F7 y está documentada como limitación.
- Cuota diaria por institución (`AI_DAILY_JOB_QUOTA`, por defecto 50) → 429 `ai_quota_exceeded` antes de ejecutar. Cancelar un job terminado devuelve 409.
- Los jobs guardan texto del docente y respuestas desidentificadas sólo si el flujo las requiere; nunca datos personales ni PII en metadatos.

## Candidatos y rúbricas

- Cada candidato se valida con el validador de preguntas existente (tipo, puntos, cardinalidad, claves, unicidad). Una salida inválida falla el job con `invalid_output` y no crea candidatos.
- Aceptar un candidato crea una versión normal en el banco, con el docente como autor y auditoría; editar o rechazar queda registrado. Nunca se publica automáticamente ni se salta la aprobación docente.
- La sugerencia de puntuación devuelve puntos por criterio acotados a su máximo, justificación verificable y total calculado por el servidor. Un criterio por encima del máximo, un total excedido o una justificación ausente falla con `invalid_suggestion` y no escribe ninguna revisión de nota. La nota final siempre la aplica el docente por el flujo manual auditado.

## Biblioteca curada

`draft → in_review → approved | rejected`. Sólo curaduría aprueba o rechaza; el autor edita su borrador. Importar un ítem aprobado al banco crea una versión nueva con atribución y auditoría. Metadatos obligatorios: materia, licencia y fuente; `alt_text` se guarda como metadato de accesibilidad.

**Imágenes fuera de F4.** MED-01 menciona contenidos e imágenes curadas. F4 entrega el contenido y deja `alt_text` listo, pero no almacena ni sirve archivos: agregar una carga de imágenes sin almacenamiento de objetos sería una función falsa. La curación de imágenes llega con el almacenamiento de objetos y sus permisos, en una fase posterior, junto con la política de retención. Esta desviación queda registrada aquí y en el roadmap.

**Alcance de importación y lectura.** Importar al banco es una acción docente, porque crea una pregunta con autor; curaduría aprueba y rechaza pero no importa. El estudiante no tiene acceso a la biblioteca en F4 porque no existen adjuntos que consumir; se revisará con las imágenes.

## Fuera de F4

Llamadas a proveedores externos, modelos fijados, inferencia de rasgos personales, razonamiento interno del modelo, publicación automática y uso de IA para integridad o sanciones.

## Adenda: configuración por institución

La administración puede elegir el proveedor (`disabled` o `synthetic`) y el cupo diario por institución; dejar el campo vacío hereda el valor del despliegue (`AI_PROVIDER`, `AI_DAILY_JOB_QUOTA`). La elección de la institución nunca habilita un proveedor con credenciales reales: eso sigue siendo un paso de operación en el backend, con su propia autorización. La tabla `ai_settings` guarda sólo esas dos preferencias; no existen columnas para claves ni tokens, y la pantalla las explica pero no las pide.
