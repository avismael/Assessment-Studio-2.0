import { useEffect, useRef, useState } from "react";

const stages = [
  {
    label: "Preparar",
    workspace: "Banco de preguntas",
    title: "Ciencias · ciclo del agua",
    context: "7.º grado · Evaluación de unidad",
    status: "Versión 1",
    rows: [
      ["01", "Cambios de estado", "Selección única"],
      ["02", "Etapas del ciclo del agua", "Ordenamiento"],
      ["03", "Agua y temperatura", "Respuesta numérica"],
    ],
    takeaway: "La versión publicada conserva la composición y el puntaje de la evaluación.",
  },
  {
    label: "Aplicar",
    workspace: "Portal estudiantil",
    title: "Evaluación en curso",
    context: "Ciencias · ciclo del agua",
    status: "Pregunta 1 de 3",
    question: "¿Cómo se llama el paso del agua líquida a vapor?",
    options: ["Condensación", "Evaporación"],
    takeaway: "El portal muestra el progreso, el tiempo y el estado de guardado.",
  },
  {
    label: "Revisar",
    workspace: "Libro de notas",
    title: "Resultados del período",
    context: "Ciencias · 7.º grado",
    status: "Primer período",
    rows: [
      ["01", "Registro 01", "Confirmada · 8,5"],
      ["02", "Registro 02", "Pendiente"],
      ["03", "Registro 03", "Ausente"],
    ],
    takeaway: "El libro distingue una nota confirmada de una pendiente o una ausencia.",
  },
] as const;

export function ProductPreview() {
  const [active, setActive] = useState(0);
  const preview = useRef<HTMLElement>(null);
  const stage = stages[active];

  useEffect(() => {
    // A direct fragment URL can load before React has rendered the target.
    if (window.location.hash === "#recorrido") preview.current?.focus();
  }, []);

  return (
    <section
      ref={preview}
      id="recorrido"
      tabIndex={-1}
      aria-labelledby="preview-title"
      className="landing-grid min-w-0 scroll-mt-24 rounded-3xl border border-primary/20 p-3 sm:p-6 lg:p-7"
    >
      <div className="card overflow-hidden border border-base-300 bg-base-100 shadow-xl shadow-base-content/10">
        <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b border-base-300 px-4 py-3 sm:px-5">
          <h2 id="preview-title" className="text-sm font-semibold">Así se usa</h2>
          <span className="badge badge-ghost text-xs">Vista ilustrativa</span>
        </div>

        <div role="group" aria-label="Etapas de la evaluación" className="grid grid-cols-3 gap-1 bg-base-200 p-2 sm:gap-2">
          {stages.map(({ label }, index) => (
            <button
              key={label}
              type="button"
              aria-pressed={active === index}
              aria-controls="preview-stage"
              className={`btn min-h-11 px-1 text-sm motion-reduce:transition-none ${active === index ? "btn-primary" : "btn-ghost"}`}
              onClick={() => setActive(index)}
            >
              {label}
            </button>
          ))}
        </div>

        <div id="preview-stage" aria-live="polite" aria-atomic="true" className="p-4 sm:p-5">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p className="text-xs font-semibold text-primary">{stage.workspace}</p>
              <p className="mt-1 text-lg font-bold tracking-tight sm:text-xl">{stage.title}</p>
              <p className="text-xs text-base-content/80 sm:text-sm">{stage.context}</p>
            </div>
            <span className="badge badge-outline border-base-300 text-xs">{stage.status}</span>
          </div>
          {"question" in stage ? (
            <div className="mt-4 rounded-field border border-base-300 p-3">
              <p className="text-sm font-semibold">{stage.question}</p>
              <ol type="A" className="mt-2 list-[upper-alpha] space-y-1 ps-6 text-sm">
                {stage.options.map((option) => <li key={option}>{option}</li>)}
              </ol>
              <p className="mt-2 text-xs text-base-content/80">Sin responder · 18 min restantes</p>
            </div>
          ) : (
            <ul className="mt-4 divide-y divide-base-300 rounded-field border border-base-300">
              {stage.rows.map(([number, title, detail]) => (
                <li key={number} className="flex items-center gap-2.5 px-2.5 py-2 sm:gap-3">
                  <span aria-hidden="true" className="grid size-7 shrink-0 place-items-center rounded-md bg-base-200 text-xs font-semibold tabular-nums">
                    {number}
                  </span>
                  <span className="grid gap-x-2 sm:grow sm:grid-cols-[1fr_auto] sm:items-center">
                    <span className="text-sm font-medium">{title}</span>
                    <span className="text-xs text-base-content/80">{detail}</span>
                  </span>
                </li>
              ))}
            </ul>
          )}
          <p className="mt-4 min-h-[2lh] border-s-2 border-primary ps-3 text-sm leading-snug text-base-content/90">
            {stage.takeaway}
          </p>
        </div>
      </div>
    </section>
  );
}
