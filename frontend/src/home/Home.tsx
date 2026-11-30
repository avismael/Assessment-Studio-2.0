import { Link } from "react-router";

import { ProductPreview } from "./ProductPreview";

const icons = {
  arrow: "M5 12h14m-6-6 6 6-6 6",
  book: "M12 6v15m0-15C9 3 5 3 2 4v15c4-1 7 0 10 2 3-2 6-3 10-2V4c-3-1-7-1-10 2Z",
  activity: "M3 12h4l3-7 4 14 3-7h4",
  spark: "M12 2 9.5 9.5 2 12l7.5 2.5L12 22l2.5-7.5L22 12l-7.5-2.5L12 2Z",
  qr: "M3 3h6v6H3zM15 3h6v6h-6zM3 15h6v6H3zM15 15h3v3h3v3m-6 0v-2m6-4v1",
  chart: "M4 4v16h16M9 16v-4m5 4V8m5 8V5",
  screen: "M3 4h18v13H3zM8 21h8m-4-4v4",
  shield: "M12 22s7-3 7-9V5l-7-3-7 3v8c0 6 7 9 7 9Zm-3-10 2 2 4-4",
  check: "m5 12 4 4L19 6",
};

function Icon({ name, className = "size-5" }: { name: keyof typeof icons; className?: string }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" className={className}>
      <path d={icons[name]} />
    </svg>
  );
}

const moments = [
  {
    title: "Preparar",
    lead: "De la primera pregunta a la publicación.",
    detail: "Arma la evaluación con tu banco de preguntas, define el puntaje y publícala para un grupo, con fechas y reglas de intentos.",
  },
  {
    title: "Aplicar",
    lead: "En línea o en papel, según el aula.",
    detail: "En línea, el estudiante ingresa con PIN, cuenta con autoguardado y recibe un comprobante al entregar. En papel, puedes imprimir versiones A/B con QR.",
  },
  {
    title: "Revisar",
    lead: "De la calificación al próximo repaso.",
    detail: "Revisa respuestas, consulta las notas del período y usa el análisis por pregunta para preparar un borrador de repaso.",
  },
];

const workspaces = [
  { icon: "book", name: "Evaluaciones", description: "Crea preguntas, publica versiones y asigna evaluaciones a tus grupos." },
  { icon: "activity", name: "Soporte en vivo", description: "Consulta incidencias de conexión y envía mensajes durante la evaluación." },
  { icon: "spark", name: "Asistente de IA", description: "Explora la biblioteca curada y, donde esté habilitada, usa la asistencia con datos de ejemplo y revisión docente." },
  { icon: "qr", name: "Papel y QR", description: "Imprime versiones A/B con hojas de respuestas e ingresa los resultados con un registro de cambios." },
  { icon: "chart", name: "Libro y analítica", description: "Consulta notas por período y detecta qué preguntas conviene repasar con el grupo." },
  { icon: "screen", name: "Classroom", description: "Exporta el libro de notas para trasladar resultados. La publicación directa a Classroom aún no está disponible." },
] as const;

const privacy = [
  "Cada institución solo ve sus propios datos.",
  "Las claves de respuesta permanecen en el servidor.",
  "Sin cámara ni biometría.",
  "La IA está deshabilitada por defecto.",
];

export function Home() {
  return (
    <>
      <section aria-labelledby="home-title" className="landing-hero border-b border-base-300">
        <div className="mx-auto grid max-w-7xl items-center gap-10 px-4 py-12 sm:px-8 sm:py-20 lg:grid-cols-[0.92fr_1fr] lg:gap-12 lg:py-24">
          <div>
            <p className="mb-5 flex items-center gap-2.5 text-sm font-semibold text-primary">
              <span aria-hidden="true" className="h-0.5 w-6 rounded-full bg-primary" />
              Plataforma de evaluación educativa
            </p>
            <h1 id="home-title" className="text-[clamp(2.5rem,6vw,5.5rem)] leading-[1.02] font-bold tracking-[-0.065em] text-balance">
              Del banco de preguntas al libro de notas.
            </h1>
            <p className="mt-6 max-w-[47ch] text-lg leading-relaxed text-base-content/85">
              Prepara, aplica y revisa evaluaciones en un solo lugar.
              Pasa de una idea para tu clase a resultados que te ayudan a decidir qué enseñar después.
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-2 sm:gap-4">
              <Link to="/app" className="btn btn-primary min-h-12 px-5 motion-reduce:transition-none">
                Ingresar al panel <Icon name="arrow" />
              </Link>
              <a href="#recorrido" className="btn btn-ghost min-h-12 motion-reduce:transition-none">
                Explorar el recorrido
              </a>
            </div>
            <p className="mt-4 text-sm text-base-content/80">
              ¿Tienes una evaluación asignada?{" "}
              <Link to="/app/estudiante" className="link link-primary inline-block min-h-11 content-center font-semibold underline-offset-4">
                Portal estudiantil
              </Link>
            </p>
          </div>
          <ProductPreview />
        </div>
      </section>

      <section aria-labelledby="workflow-title" className="mx-auto max-w-7xl px-4 py-14 sm:px-8 sm:py-20">
        <h2 id="workflow-title" className="text-3xl font-bold tracking-tight sm:text-4xl">Cómo funciona</h2>
        <ol className="mt-8 grid gap-7 md:grid-cols-3">
          {moments.map(({ title, lead, detail }, index) => (
            <li key={title} className="border-t border-base-300 pt-4">
              <div className="flex items-center gap-3">
                <span aria-hidden="true" className="grid size-9 place-items-center rounded-full bg-primary/10 text-sm font-semibold text-primary">
                  0{index + 1}
                </span>
                <h3 className="text-xl font-bold tracking-tight">{title}</h3>
              </div>
              <p className="mt-4 font-semibold">{lead}</p>
              <p className="mt-2 max-w-[46ch] leading-relaxed text-base-content/85">{detail}</p>
            </li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="workspaces-title" className="border-y border-base-300 bg-base-100">
        <div className="mx-auto max-w-7xl px-4 py-14 sm:px-8 sm:py-20">
          <h2 id="workspaces-title" className="text-3xl font-bold tracking-tight sm:text-4xl">Espacios de trabajo</h2>
          <p className="mt-3 max-w-[60ch] leading-relaxed text-base-content/85">
            Herramientas para crear, acompañar y calificar. El panel organiza lo que puedes hacer según tu rol en la institución.
          </p>
          <ul className="mt-8 grid gap-px overflow-hidden rounded-box border border-base-300 bg-base-300 sm:grid-cols-2 lg:grid-cols-3">
            {workspaces.map(({ icon, name, description }) => (
              <li key={name} className="bg-base-100 p-5 sm:p-6">
                <Icon name={icon} className="size-6 text-primary" />
                <h3 className="mt-4 text-lg font-bold">{name}</h3>
                <p className="mt-1.5 max-w-[35ch] leading-relaxed text-base-content/85">{description}</p>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <div className="mx-auto max-w-7xl px-4 py-14 sm:px-8 sm:py-20">
        <section aria-labelledby="privacy-title" className="grid gap-6 rounded-3xl border border-primary/20 bg-primary/5 p-5 sm:p-8 md:grid-cols-2 lg:p-10">
          <div>
            <Icon name="shield" className="size-8 text-primary" />
            <h2 id="privacy-title" className="mt-4 text-3xl font-bold tracking-tight sm:text-4xl">Privacidad por diseño</h2>
            <p className="mt-3 max-w-[42ch] leading-relaxed text-base-content/85">
              El servidor controla los plazos y los permisos de cada evaluación. La calificación final queda bajo responsabilidad docente.
            </p>
          </div>
          <ul className="grid content-center gap-3">
            {privacy.map((promise) => (
              <li key={promise} className="flex items-start gap-3 border-b border-base-content/15 pb-3 last:border-0 last:pb-0">
                <Icon name="check" className="mt-0.5 size-5 shrink-0 text-primary" />
                {promise}
              </li>
            ))}
          </ul>
        </section>

        <section aria-labelledby="access-title" className="mt-14 sm:mt-20">
          <h2 id="access-title" className="text-3xl font-bold tracking-tight sm:text-4xl">Elige cómo ingresar</h2>
          <div className="mt-6 grid gap-4 md:grid-cols-2">
            <article className="card card-border bg-base-100">
              <div className="card-body items-start sm:p-7">
                <h3 className="card-title">Personal de la institución</h3>
                <p className="leading-relaxed text-base-content/85">
                  Inicia sesión con tu cuenta de personal para administrar la institución, preparar evaluaciones o revisar resultados.
                </p>
                <Link to="/app" className="btn btn-primary mt-3 min-h-11 motion-reduce:transition-none">Ingresar al panel</Link>
              </div>
            </article>
            <article className="card card-border bg-base-100">
              <div className="card-body items-start sm:p-7">
                <h3 className="card-title">Estudiantes</h3>
                <p className="leading-relaxed text-base-content/85">
                  ¿Te asignaron una evaluación? Ten a mano los datos de tu institución, el código de la evaluación, tu NIE y tu PIN.
                </p>
                <Link to="/app/estudiante" className="btn btn-outline mt-3 min-h-11 motion-reduce:transition-none">Abrir portal estudiantil</Link>
              </div>
            </article>
          </div>
        </section>
      </div>
    </>
  );
}

export function HomeFooter() {
  return (
    <footer className="border-t border-base-300 bg-base-100">
      <div className="footer footer-vertical mx-auto max-w-7xl gap-2 px-4 py-6 sm:footer-horizontal sm:items-center sm:px-8">
        <p className="font-bold tracking-tight">Assessment Studio 2.0</p>
        <p className="text-base-content/80 sm:justify-self-end">Plataforma independiente de evaluación educativa</p>
      </div>
    </footer>
  );
}
