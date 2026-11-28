# Assessment UI — daisyUI
**Obligatorio:** daisyUI 5 sobre Tailwind CSS 4; React/TS/Vite. No shadcn. Ver https://daisyui.com/docs/install/react/ y https://daisyui.com/docs/themes/.

Temas propuestos: `assessment-light`, `assessment-dark`. Paleta base (validar contraste):
| Token | Claro | Oscuro |
|---|---|---|
| primary | #4F46E5 | #A5B4FC |
| secondary | #7C3AED | #C4B5FD |
| accent | #0E7490 | #67E8F9 |
| base-100 | #FFFFFF | #1E293B |
| base-200 | #F1F5F9 | #0F172A |
| base-300 | #E2E8F0 | #334155 |
| base-content | #1E293B | #F1F5F9 |
| success | #15803D | #86EFAC |
| warning | #92400E | #FCD34D |
| error | #B91C1C | #FCA5A5 |

Correspondencia daisyUI: `drawer`, `navbar`, `menu`, `breadcrumbs`, `card`, `stats`, `table`, `tabs`, `fieldset`, `input`, `select`, `textarea`, `checkbox`, `radio`, `btn`, `modal`, `alert`, `badge`, `progress`, `skeleton`, `toast`, `tooltip`, `collapse`, `steps`. Usar tokens `bg-base-100`, `text-base-content`, `btn-primary` en lugar de colores repetidos; componentes propios sólo cuando la semántica lo exige. daisyUI provee estilos; la app implementa comportamiento y accesibilidad.

Tipografía sistema o fuente web autohospedada con licencia, cuerpo 16px, escalas 12/14/16/20/24/32; espacio 4/8/12/16/24/32; objetivos táctiles 44px; contenedores legibles; iconos con nombre accesible. Persistir preferencia de tema local (no datos sensibles), iniciar con preferencia del sistema. Contraste AA, foco visible, motion reducido. Impresión con CSS separado, fondo blanco y sin navegación.

## Integración de F0
Vite usa `@tailwindcss/vite` y el plugin de React. Los temas se registran con `@plugin "daisyui/theme"` en [`frontend/src/styles.css`](../frontend/src/styles.css) y se seleccionan con `data-theme` en el elemento raíz. Solo se guarda la preferencia de tema; si el almacenamiento está bloqueado, el cambio todavía se aplica en la página. La demostración usa barra responsiva con enlaces; el drawer para módulos de negocio no forma parte de F0. Playwright y axe comprueban navegación, foco y contraste como prueba de humo, no como certificación WCAG.
