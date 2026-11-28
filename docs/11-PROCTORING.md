# Smart Proctor — supervisión proporcional
MVP: conexión, progreso, último contacto, eventos voluntariamente informados por el navegador. F3: visibilidad/fullscreen y mensajería; cámara sólo en piloto explícitamente autorizado, desactivada por defecto. No acceso remoto a equipo ni captura de pantalla, no grabación continua, no biometría, no inferencia de atención/emoción ni perfil de riesgo del alumno. No se evalúa conducta por apariencia.
| Evento | Tratamiento propuesto |
|---|---|
| heartbeat perdido | estado sin conexión, sin acusación; recuperación automática |
| visibilitychange / fullscreenchange | aviso técnico, dedup por transición, no cuenta varias veces mismo incidente |
| cámara no disponible / poca luz | ayuda técnica, alternativa sin cámara |
| detector no encuentra rostro | indicación de calidad de encuadre local, no prueba de fraude |
| cámara o micrófono denegados | opción equivalente, no anulación |
| reporte de supervisor | motivo, revisión, resolución y derecho a aclaración |

El manual de referencia distingue alertas, avisos y señales informativas, contempla fotos y reactivación, pero no obliga a replicar sus umbrales. No implementar detección de celulares/libros/voz como sanción. Su factibilidad, equidad y necesidad deberán estudiarse antes de incorporarla. No transmitir video en vivo de estudiantes; panel muestra estados, no mosaico de cámaras. Sólo si una evaluación de impacto demuestra necesidad y existe base autorizada, estudiar evidencia puntual con permisos, cifrado y retención mínima; sin fotos por defecto. Nunca usar PIN estático global: reactivación por supervisor autenticado, token único de vida breve si hay necesidad offline (no asumir revocación offline).

Preflight: capacidad, permiso explícito, prueba local, conexión al servidor, fullscreen si soportado, TTS si disponible. HTTPS o localhost para cámara. No prometer detectar todos los monitores ni bloquear Alt+Tab; API navegador no garantiza control del OS. Señales no confiables por sí solas; pausa sólo por regla técnica explícita y reversible, sin pérdida de respuesta. No bloquear salida de emergencia.

Panel: filtro por grupo/estado, línea de tiempo, resolución de incidencias, mensaje, pausa/reanuda, extensión autorizada y nuevo intento. Cada comando con motivo, idempotencia, permiso y acuse. Las reglas se muestran antes de empezar. Prueba con equipos lentos, luz desigual, discapacidad, red intermitente y falsos positivos; aprobación institucional antes de activación real.
