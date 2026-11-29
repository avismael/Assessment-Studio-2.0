# ADR-015: papel, QR y digitación por versión en F5

**Estado:** aceptado el 29 de noviembre de 2026 para F5. No autoriza datos reales.

F5 permite aplicar la misma evaluación en papel con versiones A/B, hojas de respuesta identificables y digitación posterior. La regla de nota es la misma que en digital.

## Versiones

- Una versión es un **mapeo congelado**: guarda el orden de ítems y de opciones derivado de una semilla del servidor, junto con la referencia a la versión publicada del examen. Imprimir dos veces la misma versión produce el mismo layout y el mismo mapeo de corrección.
- Crear versiones nunca modifica la versión publicada ni los intentos existentes. La equivalencia entre versiones se prueba con un fixture: el mismo patrón de respuestas correctas produce idéntico puntaje en A y en B.

## Impresión

- La impresión se sirve como HTML listo para imprimir con CSS de impresión y una página separada de hoja de respuestas por código. El PDF se produce desde el diálogo del navegador y se prueba con `page.pdf()` de Playwright.
- La exportación a Word queda **fuera de F5**: no hay una librería segura disponible y generar un `.docx` falso sería peor que no exportar. Queda registrado aquí y en el roadmap.
- Cada hoja lleva un QR con un payload compacto: institución, asignación, versión del examen, variante y código de hoja. El QR es una ayuda de búsqueda, no una credencial: la digitación exige sesión autenticada de personal y validación en el servidor.

## Digitación en papel

- La primera digitación crea o reanuda el intento en papel con el mapeo de la variante, escribe las respuestas con revisión y califica con el mismo calificador objetivo del flujo digital.
- Cada digitación requiere `Idempotency-Key`, permiso por recurso y un evento de auditoría con actor, hoja y resultado. Repetir la misma clave devuelve el mismo resultado; la misma clave con otro cuerpo es 409. Una corrección crea una revisión nueva y la anterior queda intacta (T10).
- Las hojas no llevan datos personales impresos: el código identifica la hoja y el estudiante se asocia en el sistema, no en el papel.
- La digitación es una acción de personal y ocurre fuera de la ventana en línea por diseño: no se aplican `starts_at`/`ends_at` ni `max_attempts` al intento de papel, y cada entrada queda auditada con actor y hoja.

## Iframe (T14)

El portal detecta que está embebido y muestra un aviso claro para abrir la evaluación en su propia pestaña. No intenta escapar del marco, no bloquea la salida de emergencia y no infiere intención.

## Fuera de F5

Exportación a Word, reconocimiento óptico de marcas, lectura automática de QR por cámara del estudiante, firma criptográfica de hojas y almacenamiento de imágenes escaneadas.
