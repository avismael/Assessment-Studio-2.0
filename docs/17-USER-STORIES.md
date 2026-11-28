# Historias y criterios de aceptación
| ID / fase | Como… quiero… para… | Aceptación (Dado/Cuando/Entonces) |
|---|---|---|
| US01 F1 | admin, crear institución y asignar rol | Dado admin autorizado, al invitar docente, sólo obtiene permisos del tenant elegido |
| US02 F1 | docente, importar nómina | Dado CSV con duplicados, al previsualizar, se señalan errores sin modificar DB |
| US03 F2 | docente, reutilizar ítems | Dado ítem publicado, al editarlo, se crea versión nueva |
| US04 F2 | docente, publicar por grupo | Dado examen válido, al publicar, código sólo admite elegibles autenticados |
| US05 F2 | estudiante, guardar y retomar | Dado intento activo, al recargar offline, ve cola local y recupera estado al conectar |
| US06 F2 | estudiante, confirmar entrega | Dado envío repetido, obtiene mismo recibo |
| US07 F3 | supervisor, ver estado y ayudar | Dado estudiante sin conexión, panel indica estado técnico, no fraude |
| US08 F4 | docente, generar preguntas | Dado texto e indicador, candidatos editables; ninguna publicación automática |
| US09 F4 | docente, revisar abierta | Dada sugerencia IA, nota sólo se publica al confirmar |
| US10 F5 | docente, aplicar papel | Dada versión impresa, digitación aplica clave de esa versión |
| US11 F6 | docente, detectar dificultad | Dadas respuestas calificadas, muestra n y porcentaje, faltantes separados |
| US12 F6 | comité, aprobar instrumento | Dado permiso asignado, registra decisión y versión sin editar respuestas |
| US13 F7 | docente, exportar a Classroom | Dado mapeo revisado, envía borrador sólo a tarea permitida |
| US14 F7 | responsable técnico, restaurar | Dado backup, verifica en ambiente aislado integridad y RPO/RTO |
