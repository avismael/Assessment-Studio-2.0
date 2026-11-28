# Frontend · F0

Con Node 26.13.0 LTS y npm 11.20.0, desde `frontend/`:

```sh
npm ci --ignore-scripts
npm run dev
```

Abrí `http://127.0.0.1:5173/`. `/` y `/guia` son rutas de la demostración; no hay autenticación ni operaciones sobre estudiantes. Los temas daisyUI `assessment-light` y `assessment-dark` se definen en `src/styles.css`.

```sh
npm run lint
npm run typecheck
npm run build
npm exec -- playwright install chromium firefox webkit
npm run test:smoke
```

El humo usa el build de producción en loopback (puerto 4173). En Ubuntu, si faltan dependencias del sistema, consultá los requisitos de Playwright antes de instalarlas.
