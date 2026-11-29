import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Navigate, Route, Routes, useLocation } from "react-router";

import { applyTheme } from "./theme";
import type { Theme } from "./theme";
import { F1App } from "./f1/F1App";
import { StudentPortal } from "./f2/student/StudentPortal";

const moments = [
  {
    title: "Preparar",
    intro: "Construí el instrumento y dejá la asignación lista.",
    items: [
      "Banco de preguntas con versiones inmutables.",
      "Evaluación versionada con composición y puntaje.",
      "Asignaciones con grupo, ventana y política de intentos.",
    ],
  },
  {
    title: "Aplicar",
    intro: "El estudiante rinde con las reglas del servidor.",
    items: [
      "Portal con PIN por estudiante.",
      "Plazo decidido por el servidor, con autoguardado.",
      "Entrega idempotente y recibo verificable.",
      "Aplicación en papel con QR y digitación auditada.",
    ],
  },
  {
    title: "Revisar",
    intro: "Calificá con evidencia y explicá los resultados.",
    items: [
      "Calificación con revisión manual auditada.",
      "Libro de notas por período con políticas versionadas.",
      "Analítica con denominador visible y guardas explícitas.",
      "Material de repaso que queda en borrador.",
    ],
  },
] as const;

const workspaces = [
  {
    name: "Evaluaciones",
    description: "Preguntas, publicación versionada y asignaciones con PIN por estudiante.",
  },
  {
    name: "Soporte en vivo",
    description: "Estado técnico, incidencias deduplicadas, mensajes y comandos auditados.",
  },
  {
    name: "Asistente de IA",
    description: "Generación asistida con aprobación docente y biblioteca curada.",
  },
  {
    name: "Papel y QR",
    description: "Versiones A/B, impresión con hoja de respuestas y digitación auditada.",
  },
  {
    name: "Libro y analítica",
    description: "Notas por período, indicadores con guardas y material de repaso.",
  },
  {
    name: "Classroom",
    description: "Integración opcional deshabilitada por defecto y aplicación instalable.",
  },
] as const;

const privacy = [
  "Cada institución solo ve sus propios datos.",
  "Las claves de respuesta viven solo en el backend.",
  "Sin cámara ni biometría.",
  "La IA está deshabilitada por defecto.",
] as const;

function Home() {
  return (
    <div className="space-y-16">
      <section aria-labelledby="home-title" className="grid items-center gap-10 lg:grid-cols-[1.3fr_1fr]">
        <div>
          <p className="badge badge-outline">Plataforma de evaluación educativa</p>
          <h1
            id="home-title"
            className="mt-5 max-w-2xl text-4xl font-bold leading-tight tracking-tight sm:text-5xl"
          >
            Preparar, aplicar y revisar evaluaciones en una sola plataforma.
          </h1>
          <p className="mt-5 max-w-prose text-lg leading-relaxed">
            Assessment Studio 2.0 acompaña a instituciones, docentes y estudiantes durante todo el
            ciclo de una evaluación: desde el banco de preguntas hasta el libro de notas del
            período.
          </p>
          <Link to="/app" className="btn btn-primary mt-7 min-h-11 motion-reduce:transition-none">
            Ingresar al panel
          </Link>
        </div>
        <section aria-labelledby="audience-title" className="card border border-base-300 bg-base-100">
          <div className="card-body gap-4 border-t-4 border-primary">
            <h2 id="audience-title" className="card-title">
              Para quién
            </h2>
            <dl className="divide-y divide-base-300">
              <div className="py-3">
                <dt className="font-semibold">Instituciones</dt>
                <dd className="text-sm leading-relaxed text-base-content/70">
                  Administran sus materias, grupos, personal y políticas de calificación aisladas
                  del resto.
                </dd>
              </div>
              <div className="py-3">
                <dt className="font-semibold">Docentes</dt>
                <dd className="text-sm leading-relaxed text-base-content/70">
                  Preparan el instrumento, acompañan la aplicación y revisan con evidencia.
                </dd>
              </div>
              <div className="py-3">
                <dt className="font-semibold">Estudiantes</dt>
                <dd className="text-sm leading-relaxed text-base-content/70">
                  Rinden con su PIN, ven el plazo real del servidor y conservan sus respuestas si
                  se corta la conexión.
                </dd>
              </div>
            </dl>
          </div>
        </section>
      </section>

      <section aria-labelledby="moments-detail" className="space-y-6">
        <h2 id="moments-detail" className="text-2xl font-bold tracking-tight">
          Cómo funciona
        </h2>
        <div className="grid gap-4 md:grid-cols-3">
          {moments.map((moment) => (
            <article key={moment.title} className="card border border-base-300 bg-base-100">
              <div className="card-body gap-3">
                <h2 className="card-title text-lg">{moment.title}</h2>
                <p className="text-sm leading-relaxed text-base-content/70">{moment.intro}</p>
                <ul className="list-disc space-y-2 ps-5 text-sm leading-relaxed marker:text-primary">
                  {moment.items.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </div>
            </article>
          ))}
        </div>
      </section>

      <section aria-labelledby="workspaces-title" className="space-y-6">
        <div className="space-y-2">
          <h2 id="workspaces-title" className="text-2xl font-bold tracking-tight">
            Espacios de trabajo
          </h2>
          <p className="max-w-prose text-base-content/70">
            Seis espacios cubren la preparación, la aplicación, la revisión y la integración con
            herramientas del aula.
          </p>
        </div>
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {workspaces.map((workspace) => (
            <li key={workspace.name} className="card border border-base-300 bg-base-100">
              <div className="card-body gap-2">
                <h3 className="card-title text-lg">{workspace.name}</h3>
                <p className="text-sm leading-relaxed text-base-content/80">
                  {workspace.description}
                </p>
              </div>
            </li>
          ))}
        </ul>
      </section>

      <section
        aria-labelledby="privacy-title"
        className="rounded-box border border-base-300 bg-base-100 p-6 sm:p-8"
      >
        <h2 id="privacy-title" className="text-2xl font-bold tracking-tight">
          Privacidad por diseño
        </h2>
        <p className="mt-2 max-w-prose text-base-content/70">
          Las decisiones sensibles quedan del lado del servidor y a la vista de la institución.
        </p>
        <ul className="mt-5 grid gap-3 sm:grid-cols-2">
          {privacy.map((promise) => (
            <li key={promise} className="flex gap-3 rounded-field bg-base-200 p-4">
              <span aria-hidden="true" className="font-bold text-primary">
                ✓
              </span>
              <span className="text-sm leading-relaxed">{promise}</span>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="cta-title" className="rounded-box bg-base-100 p-6 sm:p-8">
        <h2 id="cta-title" className="text-2xl font-bold tracking-tight">
          Empezá por el panel
        </h2>
        <p className="mt-2 max-w-prose text-base-content/70">
          Iniciá sesión con tu cuenta de personal para preparar la próxima evaluación.
        </p>
        <Link to="/app" className="btn btn-primary mt-6 min-h-11 motion-reduce:transition-none">
          Ingresar al panel
        </Link>
      </section>
    </div>
  );
}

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
        <div className="navbar mx-auto flex-wrap gap-x-6 gap-y-1 px-4 sm:px-8">
          <span className="me-auto text-lg font-bold tracking-tight">Assessment Studio 2.0</span>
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
        className="mx-auto max-w-6xl scroll-mt-24 px-4 py-12 sm:px-8 sm:py-20">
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
    </>
  );
}
