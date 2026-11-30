import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Navigate, Route, Routes, useLocation } from "react-router";

import { applyTheme } from "./theme";
import type { Theme } from "./theme";
import { F1App } from "./f1/F1App";
import { StudentPortal } from "./f2/student/StudentPortal";
import { Home, HomeFooter } from "./home/Home";

const workspaceTitles: ReadonlyArray<[string, string]> = [
  ["/app/estudiante", "Portal estudiantil"],
  ["/app/accept", "Aceptar invitación"],
  ["/app/guia", "Guía"],
  ["/app/f2", "Evaluaciones"],
  ["/app/f3", "Soporte en vivo"],
  ["/app/f4", "Asistente de IA"],
  ["/app/f5", "Papel y QR"],
  ["/app/f6", "Libro y analítica"],
  ["/app/f7", "Classroom"],
];

function titleFor(pathname: string): string {
  const path = pathname.toLowerCase();
  if (path === "/") return "";
  const workspace = workspaceTitles.find(([prefix]) => path.startsWith(prefix));
  if (workspace) return `${workspace[1]} | `;
  if (path === "/app" || path === "/app/") return "Panel | ";
  return "Página no encontrada | ";
}

export function App({ initialTheme }: { initialTheme: Theme }) {
  const [theme, setTheme] = useState(initialTheme);
  const { pathname } = useLocation();
  const previousPath = useRef(pathname);
  const main = useRef<HTMLElement>(null);
  const dark = theme === "assessment-dark";
  const isHome = pathname === "/";

  useEffect(() => {
    document.title = `${titleFor(pathname)}Assessment Studio 2.0`;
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
        <div className={`navbar mx-auto flex-wrap gap-x-6 gap-y-1 px-4 sm:px-8${isHome ? " max-w-7xl" : ""}`}>
          <span className="me-auto flex items-center gap-2.5 text-lg font-bold tracking-tight">
            {isHome && (
              <img src="/icons/icon.svg" alt="" width={32} height={32} className="shrink-0" />
            )}
            Assessment Studio 2.0
          </span>
          <nav aria-label="Principal" className="flex flex-wrap items-center gap-2">
            <NavLink to="/" end className={navClass}>Inicio</NavLink>
            <NavLink to="/app" end className={navClass}>Panel</NavLink>
          </nav>
          <button type="button" aria-pressed={dark} onClick={toggleTheme}
            className="btn btn-outline min-h-11 motion-reduce:transition-none">
            Tema oscuro
          </button>
        </div>
      </header>
      <main ref={main} id="contenido" tabIndex={-1}
        className={isHome ? "scroll-mt-24" : "mx-auto max-w-6xl scroll-mt-24 px-4 py-12 sm:px-8 sm:py-20"}>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/guia" element={<Navigate to="/app/guia" replace />} />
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
      {isHome && <HomeFooter />}
    </>
  );
}
