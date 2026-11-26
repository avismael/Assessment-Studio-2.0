# Decisiones abiertas / riesgos
| ID | Decisión o riesgo | Propuesta y condición |
|---|---|---|
| D01 | Institución piloto, dueños de datos | INSE candidato; autorización formal antes de datos reales |
| D02 | Identidad estudiante | SSO o token individual; NIE no secreto |
| D03 | Ponderaciones, períodos, recuperación | configurable; verificar normativa y política institucional vigente |
| D04 | Cámara y evidencia | default off; evaluación de impacto, alternativas, aprobación; no biometría |
| D05 | Offline después del plazo | revisión de contingencia, no aceptación silenciosa |
| D06 | IA proveedor/modelo | evaluar contrato, privacidad, costo, rendimiento; modo manual |
| D07 | Infraestructura | local + Dokploy propuesto, medir capacidad, licencias y backup |
| D08 | Exámenes externos | sólo iframe permitido; no evadir restricciones |
| D09 | Classroom | OAuth y tareas del proyecto, exportación si no autorizado |
| D10 | Identidad visual | paleta propuesta, logotipo y branding pendientes |
| D11 | Retención | validar con institución y normativa; fotos no habilitadas |
| D12 | Versiones y licencias | Baseline de F0 fijado; ver [versiones, licencias y SBOM](adr/0008-bootstrap-fase-0.md). Reevaluar al actualizar dependencias. |

La [revisión de F0](adr/0008-bootstrap-fase-0.md#revisión-d01d12) separa los límites ya acordados de las decisiones que requieren aprobación en fases posteriores.

El manual de origen tiene diferencias entre texto de login y recuperación de clave, y entre preset de supervisión y valor mostrado. No se infiere implementación real: definimos reglas nuevas explícitas. No se inspeccionó backend ni se ejecutó código de la plataforma original. Las capturas incluyen identificadores personales; no se redistribuyen. Los objetivos de carga y tiempos son hipótesis para validar.
