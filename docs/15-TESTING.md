# Estrategia de pruebas
Unitarias: reglas de nota por tipo (bordes, parcial, Unicode, fracciones), máquina de estados, deadlines, permisos, equivalencia. Integración: PostgreSQL real, transacciones de inicio/entrega, concurrente último intento, revisiones, idempotencia, tenant A/B, almacenamiento privado y migraciones. E2E Playwright: docente crea grupo/ítems/publica; estudiante accede, responde, recarga, entrega; docente revisa y exporta. Datos sintéticos deterministas.
| Caso | Dado/cuando | Entonces |
|---|---|---|
| T01 TEN-01 | docente A intenta leer ID B | 404/403 sin filtración |
| T02 RUN-02 | red cae tras elegir respuesta, vuelve | una revisión confirmada, sin duplicados |
| T03 RUN-02 | doble submit misma clave | mismo recibo y una nota |
| T04 EXM-01 | se edita ítem tras publicación | intento antiguo mantiene snapshot |
| T05 RUN-03 | se retrasa reloj cliente | plazo servidor no cambia |
| T06 AI-02 | IA propone más del máximo | rechazar; no publicar |
| T07 SUP-03 | cámara ausente/permiso denegado | alternativa equivalente; no sanción |
| T08 SUP-02 | eventos duplicados y WS reconecta | una incidencia lógica, refetch consistente |
| T09 GRD-01 | abierta pendiente y ausente | estados distintos de cero |
| T10 HYB-02 | digitación repetida misma clave | no duplica; modificación auditada |
| T11 ANA-01 | n=1 o varianza 0 | no mostrar alfa/discriminación inválidos |
| T12 INT-01 | tarea de otro proyecto OAuth | error claro y exportación alternativa |
| T13 GRP-01 | NIE con cero y duplicado CSV | conserva cero; preview y sin commit parcial |
| T14 EXM-04 | iframe prohibido | aviso, no intentar evasión |
| T15 AUD-01 | editar nota | revisión anterior intacta, actor/motivo |

Accesibilidad: axe y manual teclado/lector/contraste 200% zoom, móvil 360px, tablet, escritorio; prueba de impresión. Seguridad: dependency audit, SAST, pruebas de autorización y OWASP, no escaneo de sistemas ajenos. Carga k6 o Locust: 50, 100, 350 usuarios sintéticos; iniciar simultáneo, autosave, submit, reconnect. Registrar p50/p95, errores, locks, uso CPU/RAM, no inventar resultados. Recuperación: restaurar backup en ambiente aislado y comprobar entregas.

DoD: criterios cumplidos, lint/typecheck, tests, revisión de migración y permisos, accesibilidad, docs y changelog; evidencia de ejecución. No declarar el sistema listo para producción sólo porque compila.
