import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Route, Routes, matchPath, useLocation } from "react-router";

import { applyTheme } from "./theme";
import type { Theme } from "./theme";
import { F1App } from "./f1/F1App";
import { StudentPortal } from "./f2/student/StudentPortal";

const workflow = ["Preparar el instrumento", "Aplicar la evaluación", "Revisar los resultados"];

function Home() {
  return (
    <div className="grid items-center gap-10 lg:grid-cols-[1.3fr_1fr]">
      <section>
        <span className="badge badge-outline">Vista de demostración</span>
        <h1 className="mt-5 max-w-2xl text-4xl font-bold leading-tight tracking-tight sm:text-5xl">
          Prepará tus evaluaciones en un solo lugar.
        </h1>
        <p className="mt-5 max-w-prose text-lg leading-relaxed">
          Assessment Studio 2.0 es una plataforma independiente de evaluación educativa. Esta
          primera versión muestra la navegación y los temas, sin cuentas ni datos de estudiantes.
        </p>
        <Link to="/guia" className="btn btn-primary mt-7 min-h-11 motion-reduce:transition-none">
          Conocer la base
        </Link>
      </section>
      <section aria-labelledby="workflow" className="card border border-base-300 bg-base-100">
        <div className="card-body gap-4 border-t-4 border-primary">
          <h2 id="workflow" className="card-title">Flujo previsto</h2>
          <p>Estas etapas todavía no están disponibles en la demostración.</p>
          <ol className="list-decimal divide-y divide-base-300 ps-6 marker:font-bold marker:text-primary">
            {workflow.map((step) => <li key={step} className="py-3 ps-2">{step}</li>)}
          </ol>
        </div>
      </section>
    </div>
  );
}

function Guide() {
  return (
    <section className="max-w-prose">
      <h1 className="text-4xl font-bold tracking-tight">Guía de la base</h1>
      <p className="mt-4 text-lg leading-relaxed">
        Esta demostración permite recorrer dos páginas y elegir un tema claro u oscuro. La
        preferencia se guarda solo en este navegador.
      </p>
      <div className="alert mt-6">
        <p>Todavía no podés iniciar sesión, crear evaluaciones ni registrar notas.</p>
      </div>
      <Link to="/" className="btn btn-primary mt-7 min-h-11 motion-reduce:transition-none">
        Volver al inicio
      </Link>
    </section>
  );
}

export function App({ initialTheme }: { initialTheme: Theme }) {
  const [theme, setTheme] = useState(initialTheme);
  const { pathname } = useLocation();
  const previousPath = useRef(pathname);
  const main = useRef<HTMLElement>(null);
  const dark = theme === "assessment-dark";

  useEffect(() => {
    const isDemoPath = Boolean(matchPath("/app", pathname) ?? matchPath("/app/*", pathname));
    const title = matchPath("/", pathname)
      ? ""
      : matchPath("/guia", pathname)
        ? "Guía de la base | "
        : matchPath("/app/estudiante", pathname)
          ? "Portal estudiantil | "
          : isDemoPath
            ? "Demo F1 | "
            : "Página no encontrada | ";
    document.title = `${title}Assessment Studio 2.0`;
    if (previousPath.current !== pathname) {
      previousPath.current = pathname;
      main.current?.focus();
    }
  }, [pathname]);

  function toggleTheme() {
    const nextTheme: Theme = dark ? "assessment-light" : "assessment-dark";
    applyTheme(nextTheme);
    setTheme(nextTheme);
  }

  const navClass = ({ isActive }: { isActive: boolean }) =>
    `btn btn-ghost min-h-11 motion-reduce:transition-none${isActive ? " font-bold underline underline-offset-4" : ""}`;

  return (
    <>
      <a href="#contenido" className="sr-only focus:not-sr-only focus:absolute focus:start-4 focus:top-2 focus:z-20 focus:bg-base-100 focus:p-3">
        Ir al contenido
      </a>
      <header className="z-10 border-b border-base-300 bg-base-100 sm:sticky sm:top-0">
        <div className="navbar mx-auto flex-wrap gap-x-6 gap-y-1 px-4 sm:px-8">
          <span className="me-auto text-lg font-bold tracking-tight">Assessment Studio 2.0</span>
          <nav aria-label="Principal" className="flex flex-wrap items-center gap-2">
            <NavLink to="/" end className={navClass}>Inicio</NavLink>
            <NavLink to="/guia" className={navClass}>Guía</NavLink>
            <NavLink to="/app" end className={navClass}>Demo F1</NavLink>
            <NavLink to="/app/estudiante" className={navClass}>Portal estudiantil</NavLink>
          </nav>
          <button type="button" aria-pressed={dark} onClick={toggleTheme}
            className="btn btn-outline min-h-11 motion-reduce:transition-none">
            Tema oscuro
          </button>
        </div>
      </header>
      <main ref={main} id="contenido" tabIndex={-1}
        className="mx-auto max-w-6xl scroll-mt-24 px-4 py-12 sm:px-8 sm:py-20">
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/guia" element={<Guide />} />
          <Route path="/app" element={<F1App />} />
          <Route path="/app/estudiante" element={<StudentPortal />} />
          <Route path="/app/*" element={<F1App />} />
          <Route path="*" element={
            <section>
              <h1 className="text-4xl font-bold">Página no encontrada</h1>
              <Link to="/" className="btn btn-primary mt-6 min-h-11 motion-reduce:transition-none">
                Volver al inicio
              </Link>
            </section>
          } />
        </Routes>
      </main>
    </>
  );
}
