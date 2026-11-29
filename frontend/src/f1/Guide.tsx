import { Link } from "react-router";

import type { Session } from "../api";
import { roleLabel, tenantLabel } from "../demo";

const workspaces = [
  {
    name: "Evaluaciones",
    line: "Banco de preguntas, versiones publicadas y asignaciones con PIN.",
  },
  {
    name: "Soporte en vivo",
    line: "Estado técnico por intento, incidencias, mensajes y comandos auditados.",
  },
  {
    name: "Asistente de IA",
    line: "Generación asistida, sugerencia de puntuación y biblioteca curada.",
  },
  {
    name: "Papel y QR",
    line: "Versiones A/B, impresión con hoja de respuestas y digitación.",
  },
  {
    name: "Libro y analítica",
    line: "Notas por período, indicadores con guardas y repaso.",
  },
  {
    name: "Classroom",
    line: "Integración opcional con Google Classroom, deshabilitada por defecto.",
  },
] as const;

const sections = [
  { name: "Materias", line: "Catálogo de materias de la institución; administración las crea." },
  { name: "Grupos", line: "Grupos por año, grado y sección, con su materia." },
  { name: "Nómina", line: "Inscripción por CSV con previsualización que no escribe nada." },
  { name: "Adecuaciones", line: "Tiempo extra y lectura en voz alta por estudiante." },
  { name: "Currículo", line: "Versiones con unidades, objetivos e indicadores." },
  { name: "Invitaciones", line: "Altas de personal con token de un solo uso." },
] as const;

const permissions = [
  { role: "Administración", line: "Gestiona materias, currículo, invitaciones, políticas y configuración." },
  { role: "Docencia", line: "Crea preguntas y versiones, asigna, califica y registra entradas del libro." },
  { role: "Dirección", line: "Consulta la institución, la auditoría y los agregados autorizados." },
  { role: "Curaduría", line: "Revisa y aprueba los ítems de la biblioteca curada." },
] as const;

const rules = [
  "El servidor decide el plazo: el navegador no puede extenderlo.",
  "Ninguna clave de respuesta viaja al navegador.",
  "La ausencia no es cero.",
  "La IA nunca decide la nota final.",
] as const;

export function Guide({ session }: { session: Session }) {
  return (
    <article className="max-w-3xl space-y-10">
      <header className="space-y-3">
        <p className="badge badge-outline">Ayuda</p>
        <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">Guía</h1>
        <p className="max-w-prose leading-relaxed">
          Esta guía resume cómo entrar al panel, para qué sirve cada espacio y qué reglas se aplican
          siempre. Sesión actual: {tenantLabel(session.tenant_id)} ·{" "}
          {session.roles.map((role) => roleLabel(role)).join(" · ")}.
        </p>
      </header>

      <section aria-labelledby="guide-start" className="space-y-4">
        <h2 id="guide-start" className="text-2xl font-bold tracking-tight">
          Primeros pasos
        </h2>
        <ol className="list-decimal space-y-3 ps-6 marker:font-bold marker:text-primary">
          <li>
            <p className="font-medium">Iniciá sesión</p>
            <p className="text-sm leading-relaxed text-base-content/70">
              Usá el correo y la contraseña de tu cuenta de personal e indicá la institución
              correcta. La sesión vive en una cookie segura; el token CSRF queda solo en memoria.
            </p>
          </li>
          <li>
            <p className="font-medium">Elegí la institución</p>
            <p className="text-sm leading-relaxed text-base-content/70">
              El selector ofrece las instituciones disponibles; también podés pegar el
              identificador completo si tu despliegue usa una institución distinta.
            </p>
          </li>
          <li>
            <p className="font-medium">Revisá tus roles</p>
            <p className="text-sm leading-relaxed text-base-content/70">
              Los permisos vienen de los roles de la sesión. El servidor valida cada llamada aunque
              la interfaz oculte un control.
            </p>
          </li>
        </ol>
      </section>

      <section aria-labelledby="guide-workspaces" className="space-y-4">
        <h2 id="guide-workspaces" className="text-2xl font-bold tracking-tight">
          Mapa de espacios
        </h2>
        <ul className="grid gap-3 sm:grid-cols-2">
          {workspaces.map((workspace) => (
            <li key={workspace.name} className="rounded-field border border-base-300 bg-base-100 p-4">
              <h3 className="font-semibold">{workspace.name}</h3>
              <p className="mt-1 text-sm leading-relaxed text-base-content/70">{workspace.line}</p>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="guide-sections" className="space-y-4">
        <h2 id="guide-sections" className="text-2xl font-bold tracking-tight">
          Secciones del panel
        </h2>
        <dl className="divide-y divide-base-300">
          {sections.map((section) => (
            <div key={section.name} className="grid gap-1 py-3 sm:grid-cols-[10rem_1fr] sm:gap-4">
              <dt>
                <h3 className="font-semibold">{section.name}</h3>
              </dt>
              <dd className="text-sm leading-relaxed text-base-content/70">{section.line}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section aria-labelledby="guide-permissions" className="space-y-4">
        <h2 id="guide-permissions" className="text-2xl font-bold tracking-tight">
          Permisos
        </h2>
        <dl className="divide-y divide-base-300">
          {permissions.map((permission) => (
            <div key={permission.role} className="grid gap-1 py-3 sm:grid-cols-[10rem_1fr] sm:gap-4">
              <dt className="font-semibold">{permission.role}</dt>
              <dd className="text-sm leading-relaxed text-base-content/70">{permission.line}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section aria-labelledby="guide-rules" className="space-y-4">
        <h2 id="guide-rules" className="text-2xl font-bold tracking-tight">
          Reglas que siempre se aplican
        </h2>
        <ul className="list-disc space-y-2 ps-6 text-sm leading-relaxed marker:text-primary">
          {rules.map((rule) => (
            <li key={rule}>{rule}</li>
          ))}
        </ul>
      </section>

      <Link to="/app" className="btn btn-outline min-h-11 motion-reduce:transition-none">
        Volver al panel
      </Link>
    </article>
  );
}
