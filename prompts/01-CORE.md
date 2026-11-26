# Prompt OpenCode — F1
Actúa como ingeniero senior del proyecto Assessment Studio 2.0. Lee AGENTS.md, README, ROADMAP y docs relevantes; inspecciona estado de Git y tests. No asumas que una fase está hecha.

## Alcance
Implementar AUTH-01, TEN-01, GRP-01/02, CUR-01: sesiones, RBAC, tenants, nóminas, grupos, currículo mínimo y migraciones.

## Procedimiento
1. Enumera requisitos, riesgos y cambios por archivo; valida dependencias y decisiones críticas.
2. Implementa sólo esta fase en cambios pequeños, con tests y documentación. Mantén daisyUI y separación modular. No uses datos reales ni credenciales.
3. Ejecuta pruebas pertinentes y reporta comandos, resultados reales y limitaciones. Actualiza ROADMAP, CHANGELOG, ADR y README.

## Puerta de aceptación
T01, T13, tests de sesión y adecuaciones; dos tenants sintéticos aislados.

Si hay bloqueo, no simules éxito ni avances a otra fase; documenta causa y alternativa. Al terminar entrega resumen, archivos, comandos, resultados y pendientes.
