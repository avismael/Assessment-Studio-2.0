/**
 * Banco de preguntas: list, author, version and inspect objective questions.
 * Answer keys are rendered only when the API returned them to the owning
 * teacher; nothing is persisted in browser storage.
 */

import { useCallback, useEffect, useId, useRef, useState } from "react";
import type { FormEvent } from "react";

import {
  BLOOM_OPTIONS,
  QUESTION_TYPE_OPTIONS,
  bloomLabel,
  canReadAnswerKeys,
  canWrite,
  createQuestion,
  createQuestionVersion,
  listQuestions,
  listSubjects,
  questionTypeLabel,
  readQuestionVersion,
} from "./client";
import type {
  QuestionContentInput,
  QuestionDetail,
  QuestionFilters,
  QuestionSummary,
  Subject,
} from "./client";
import { QuestionEditor } from "./QuestionEditor";
import { draftFromQuestion, emptyDraft } from "./questionAuthoring";
import type { AuthoringDraft } from "./questionAuthoring";
import {
  EmptyState,
  ErrorAlert,
  FormCard,
  LoadingBlock,
  NoteAlert,
  SectionHeading,
  StatusLine,
} from "./shared";

interface Row {
  id: string;
  text: string;
}

function record(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null ? (value as Record<string, unknown>) : {};
}

function rowsOf(value: unknown): Row[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((entry) => {
    const row = record(entry);
    if (typeof row.id !== "string") return [];
    return [{ id: row.id, text: typeof row.text === "string" ? row.text : "" }];
  });
}

function stringsOf(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string");
}

function bodyLines(type: string, body: Record<string, unknown>): string[] {
  switch (type) {
    case "single_choice":
    case "multiple_choice":
      return rowsOf(body.options).map((option) => `${option.id} — ${option.text}`);
    case "fill_blank":
      return (Array.isArray(body.blanks) ? body.blanks : []).flatMap((entry) => {
        const blank = record(entry);
        if (typeof blank.id !== "string") return [];
        const prompt = typeof blank.prompt === "string" && blank.prompt ? ` — ${blank.prompt}` : "";
        return [`${blank.id}${prompt}`];
      });
    case "matching": {
      const left = rowsOf(body.left).map((entry) => `Izquierda ${entry.id} — ${entry.text}`);
      const right = rowsOf(body.right).map((entry) => `Derecha ${entry.id} — ${entry.text}`);
      return [...left, ...right];
    }
    case "ordering":
      return rowsOf(body.items).map((item) => `${item.id} — ${item.text}`);
    default:
      return [];
  }
}

function keyLines(type: string, key: Record<string, unknown>): string[] {
  switch (type) {
    case "single_choice":
      return typeof key.correct === "string" ? [`Opción correcta: ${key.correct}`] : [];
    case "multiple_choice": {
      const correct = stringsOf(key.correct);
      return correct.length > 0 ? [`Opciones correctas: ${correct.join(", ")}`] : [];
    }
    case "true_false":
      return typeof key.correct === "boolean"
        ? [`Respuesta correcta: ${key.correct ? "Verdadero" : "Falso"}`]
        : [];
    case "short_answer": {
      const accepted = stringsOf(key.accepted);
      const lines = accepted.map((answer) => `Aceptada: ${answer}`);
      lines.push(`Distingue mayúsculas: ${key.case_sensitive === true ? "sí" : "no"}`);
      return lines;
    }
    case "numeric":
      return typeof key.value === "string" && typeof key.tolerance === "string"
        ? [`Valor: ${key.value}`, `Tolerancia absoluta: ${key.tolerance}`]
        : [];
    case "fill_blank": {
      const blanks = record(key.blanks);
      const lines = Object.entries(blanks).map(([blankId, accepted]) => {
        const answers = stringsOf(accepted);
        return `${blankId}: ${answers.join(" / ")}`;
      });
      lines.push(`Distingue mayúsculas: ${key.case_sensitive === true ? "sí" : "no"}`);
      return lines;
    }
    case "matching": {
      const pairs = record(key.pairs);
      return Object.entries(pairs).flatMap(([left, right]) =>
        typeof right === "string" ? [`${left} → ${right}`] : [],
      );
    }
    case "ordering":
      return stringsOf(key.order).length > 0
        ? [`Orden: ${stringsOf(key.order).join(" → ")}`]
        : [];
    default:
      return [];
  }
}

export function QuestionBankPanel({
  tenantId,
  roles,
}: {
  tenantId: string;
  roles: string[];
}) {
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [subjectsLoaded, setSubjectsLoaded] = useState(false);
  const [questions, setQuestions] = useState<QuestionSummary[] | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [revision, setRevision] = useState(0);

  const [filters, setFilters] = useState<QuestionFilters>({});
  const [tagFilter, setTagFilter] = useState("");

  const [selected, setSelected] = useState<QuestionSummary | null>(null);
  const [detail, setDetail] = useState<QuestionDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<unknown>(null);
  const [versionInput, setVersionInput] = useState("1");

  const [versionDraft, setVersionDraft] = useState<AuthoringDraft | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const filterId = useId();
  const inspectSeq = useRef(0);

  const showKeys = canReadAnswerKeys(roles);
  const writable = canWrite(roles);
  const mixedRoles = roles.includes("teacher") && (roles.includes("admin") || roles.includes("director"));
  const subjectName = (id: string) => {
    const subject = subjects.find((candidate) => candidate.id === id);
    return subject ? `${subject.name} (${subject.code})` : id;
  };

  useEffect(() => {
    let active = true;
    listSubjects(tenantId).then(
      (next) => {
        if (!active) return;
        setSubjects(next);
        setSubjectsLoaded(true);
      },
      (caught: unknown) => {
        if (active) setLoadError(caught);
      },
    );
    return () => {
      active = false;
    };
  }, [tenantId]);

  useEffect(() => {
    let active = true;
    listQuestions(tenantId, { ...filters, tag: tagFilter }).then(
      (next) => {
        if (!active) return;
        setQuestions(next);
        setLoadError(null);
      },
      (caught: unknown) => {
        if (!active) return;
        setLoadError(caught);
      },
    );
    return () => {
      active = false;
    };
  }, [tenantId, filters, tagFilter, revision]);

  const loading = questions === null && loadError === null;

  const reload = useCallback(() => {
    setRevision((current) => current + 1);
  }, []);

  async function inspect(question: QuestionSummary, number?: number) {
    const sequence = inspectSeq.current + 1;
    inspectSeq.current = sequence;
    setSelected(question);
    setVersionDraft(null);
    setDetail(null);
    setDetailError(null);
    setDetailLoading(true);
    setVersionInput(String(number ?? question.version));
    try {
      const data = await readQuestionVersion(tenantId, question.id, number ?? question.version);
      if (inspectSeq.current !== sequence) return;
      setDetail(data);
    } catch (caught) {
      if (inspectSeq.current !== sequence) return;
      setDetailError(caught);
    } finally {
      if (inspectSeq.current === sequence) setDetailLoading(false);
    }
  }

  async function handleCreate(input: QuestionContentInput) {
    const created = await createQuestion(tenantId, input);
    inspectSeq.current += 1;
    setStatus(`Pregunta creada con la versión ${created.version}.`);
    setDetail(created);
    setSelected(created);
    setVersionDraft(null);
    setVersionInput(String(created.version));
    reload();
  }

  async function handleVersion(input: QuestionContentInput) {
    if (!detail) return;
    const created = await createQuestionVersion(tenantId, detail.id, input);
    inspectSeq.current += 1;
    setStatus(`Nueva versión ${created.version} creada. Las versiones anteriores no cambian.`);
    setDetail(created);
    setVersionInput(String(created.version));
    setVersionDraft(null);
    reload();
  }

  async function submitVersionNumber(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected) return;
    const number = Number(versionInput);
    if (!Number.isInteger(number) || number < 1) {
      setDetailError({ code: null, message: "El número de versión debe ser un entero mayor que 0." });
      return;
    }
    await inspect(selected, number);
  }

  const detailBody = detail?.body ? bodyLines(detail.type, detail.body) : [];
  const detailKey = detail?.answer_key ? keyLines(detail.type, detail.answer_key) : [];

  return (
    <section aria-labelledby="question-bank-title" className="space-y-8">
      <SectionHeading id="question-bank-title" title="Banco de preguntas">
        Las preguntas se guardan con versiones inmutables. Publicar o asignar una versión no la
        modifica: para cambiarla se crea una versión nueva.
      </SectionHeading>

      {mixedRoles ? (
        <NoteAlert tone="warning">
          Tu cuenta combina docencia con administración o dirección. En ese caso la API devuelve
          solo el resumen de las preguntas, sin cuerpo ni clave, y no permite autorar ítems de
          evaluación. Usá una cuenta exclusivamente docente para crear preguntas y evaluaciones.
        </NoteAlert>
      ) : null}

      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]">
        <FormCard title="Nueva pregunta">
          {!writable ? (
            <NoteAlert>
              Tu rol permite consultar el banco, pero crear preguntas y versiones requiere docencia.
            </NoteAlert>
          ) : !subjectsLoaded ? (
            <LoadingBlock label="Cargando materias" />
          ) : subjects.length === 0 ? (
            <EmptyState>
              No hay materias disponibles en esta institución. Creá una materia antes de autorar
              preguntas.
            </EmptyState>
          ) : (
            <QuestionEditor
              key={`new-question-${subjects[0]?.id ?? "none"}`}
              initial={emptyDraft(subjects[0]?.id ?? "", "single_choice")}
              subjects={subjects}
              submitLabel="Crear pregunta"
              onSubmit={handleCreate}
            />
          )}
        </FormCard>

        <div className="space-y-6">
          <FormCard title="Filtros del banco">
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor={`${filterId}-subject`} className="label">
                  Filtrar por materia
                </label>
                <select
                  id={`${filterId}-subject`}
                  className="select min-h-11 w-full"
                  value={filters.subject_id ?? ""}
                  onChange={(event) =>
                    setFilters((current) => ({ ...current, subject_id: event.target.value }))
                  }
                >
                  <option value="">Todas las materias</option>
                  {subjects.map((subject) => (
                    <option key={subject.id} value={subject.id}>
                      {subject.name} ({subject.code})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor={`${filterId}-type`} className="label">
                  Filtrar por tipo
                </label>
                <select
                  id={`${filterId}-type`}
                  className="select min-h-11 w-full"
                  value={filters.type ?? ""}
                  onChange={(event) =>
                    setFilters((current) => ({ ...current, type: event.target.value }))
                  }
                >
                  <option value="">Todos los tipos</option>
                  {QUESTION_TYPE_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor={`${filterId}-bloom`} className="label">
                  Filtrar por nivel de Bloom
                </label>
                <select
                  id={`${filterId}-bloom`}
                  className="select min-h-11 w-full"
                  value={filters.bloom ?? ""}
                  onChange={(event) =>
                    setFilters((current) => ({ ...current, bloom: event.target.value }))
                  }
                >
                  <option value="">Todos los niveles</option>
                  {BLOOM_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor={`${filterId}-difficulty`} className="label">
                  Filtrar por dificultad
                </label>
                <select
                  id={`${filterId}-difficulty`}
                  className="select min-h-11 w-full"
                  value={filters.difficulty ?? ""}
                  onChange={(event) =>
                    setFilters((current) => ({ ...current, difficulty: event.target.value }))
                  }
                >
                  <option value="">Todas</option>
                  {[1, 2, 3, 4, 5].map((level) => (
                    <option key={level} value={String(level)}>
                      {level} de 5
                    </option>
                  ))}
                </select>
              </div>
              <div className="sm:col-span-2">
                <label htmlFor={`${filterId}-tag`} className="label">
                  Filtrar por etiqueta
                </label>
                <div className="flex flex-wrap gap-2">
                  <input
                    id={`${filterId}-tag`}
                    className="input min-h-11 w-full sm:max-w-xs"
                    value={tagFilter}
                    placeholder="fracciones"
                    onChange={(event) => setTagFilter(event.target.value)}
                  />
                  <button
                    type="button"
                    className="btn btn-ghost min-h-11 motion-reduce:transition-none"
                    onClick={() => {
                      setFilters({});
                      setTagFilter("");
                    }}
                  >
                    Limpiar filtros
                  </button>
                </div>
              </div>
            </div>
          </FormCard>

          {status ? <StatusLine>{status}</StatusLine> : null}

          <section className="card border border-base-300 bg-base-100" aria-labelledby="question-list-title">
            <div className="card-body gap-4">
              <h3 id="question-list-title" className="card-title text-lg">
                Preguntas propias
              </h3>
              {loading ? (
                <LoadingBlock label="Cargando preguntas" />
              ) : loadError ? (
                <ErrorAlert error={loadError} onRetry={reload} />
              ) : (questions ?? []).length === 0 ? (
                <EmptyState>
                  Todavía no hay preguntas con estos filtros. Creá la primera con el formulario.
                </EmptyState>
              ) : (
                <div className="overflow-x-auto">
                  <table className="table">
                    <caption className="sr-only">Preguntas del banco con sus versiones</caption>
                    <thead>
                      <tr>
                        <th scope="col">Enunciado</th>
                        <th scope="col">Tipo</th>
                        <th scope="col">Puntos</th>
                        <th scope="col">Versión</th>
                        <th scope="col">Acciones</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(questions ?? []).map((question) => (
                        <tr key={question.id}>
                          <td className="max-w-xs">
                            <span className="line-clamp-2">{question.stem}</span>
                            <span className="block text-xs text-base-content/60">
                              {subjectName(question.subject_id)} · {bloomLabel(question.bloom)} ·{" "}
                              dificultad {question.difficulty}/5
                            </span>
                          </td>
                          <td>{questionTypeLabel(question.type)}</td>
                          <td>{question.points}</td>
                          <td>{question.version}</td>
                          <td>
                            <button
                              type="button"
                              className="btn btn-sm min-h-11 motion-reduce:transition-none"
                              onClick={() => void inspect(question)}
                              aria-label={`Inspeccionar pregunta: ${question.stem.slice(0, 60)}`}
                            >
                              Inspeccionar
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </section>
        </div>
      </div>

      {selected ? (
        <section aria-labelledby="question-detail-title" className="card border border-base-300 bg-base-100">
          <div className="card-body gap-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h3 id="question-detail-title" className="card-title text-lg">
                  Versión de la pregunta
                </h3>
                <p className="text-sm text-base-content/70">
                  {subjectName(selected.subject_id)} · {questionTypeLabel(selected.type)}
                </p>
              </div>
              <form onSubmit={submitVersionNumber} className="flex flex-wrap items-end gap-3">
                <div>
                  <label htmlFor={`${filterId}-version`} className="label">
                    Número de versión
                  </label>
                  <input
                    id={`${filterId}-version`}
                    className="input min-h-11 w-28"
                    inputMode="numeric"
                    value={versionInput}
                    onChange={(event) => setVersionInput(event.target.value)}
                  />
                </div>
                <button type="submit" className="btn min-h-11 motion-reduce:transition-none">
                  Ver versión
                </button>
              </form>
            </div>

            {detailLoading ? <LoadingBlock label="Cargando versión" /> : null}
            {detailError ? <ErrorAlert error={detailError} /> : null}

            {detail ? (
              <div className="space-y-5">
                <dl className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
                  <div>
                    <dt className="font-semibold">Versión</dt>
                    <dd>{detail.version}</dd>
                  </div>
                  <div>
                    <dt className="font-semibold">Puntos</dt>
                    <dd>{detail.points}</dd>
                  </div>
                  <div>
                    <dt className="font-semibold">Bloom</dt>
                    <dd>{bloomLabel(detail.bloom)}</dd>
                  </div>
                  <div>
                    <dt className="font-semibold">Dificultad</dt>
                    <dd>{detail.difficulty} de 5</dd>
                  </div>
                </dl>

                <div>
                  <h4 className="font-semibold">Enunciado</h4>
                  <p className="mt-1 whitespace-pre-wrap break-words">{detail.stem}</p>
                  {detail.tags.length > 0 ? (
                    <p className="mt-2 text-sm text-base-content/70">
                      Etiquetas: {detail.tags.join(", ")}
                    </p>
                  ) : null}
                </div>

                {detailBody.length > 0 ? (
                  <div>
                    <h4 className="font-semibold">Contenido</h4>
                    <ul className="mt-1 list-disc space-y-1 ps-6">
                      {detailBody.map((line) => (
                        <li key={line} className="break-words">
                          {line}
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}

                {detail.body && detail.answer_key ? (
                  showKeys ? (
                    <div>
                      <h4 className="font-semibold">Clave de respuestas</h4>
                      <p className="text-sm text-base-content/70">
                        Privada del docente autor. No se guarda en el navegador ni se muestra en
                        vistas previas.
                      </p>
                      {detailKey.length > 0 ? (
                        <ul className="mt-2 list-disc space-y-1 ps-6">
                          {detailKey.map((line) => (
                            <li key={line} className="break-words font-mono text-sm">
                              {line}
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <p className="mt-2 text-sm">La clave no tiene una vista legible para este tipo.</p>
                      )}
                    </div>
                  ) : (
                    <NoteAlert>
                      Tu rol no recibe claves de respuestas. Solo el docente autor puede consultarlas.
                    </NoteAlert>
                  )
                ) : (
                  <NoteAlert tone="warning">
                    La API devolvió solo el resumen de esta pregunta. Las cuentas con administración
                    o dirección no reciben cuerpo ni clave; usá una cuenta exclusivamente docente.
                  </NoteAlert>
                )}

                {detail.body && detail.answer_key && showKeys ? (
                  versionDraft ? (
                    <FormCard title={`Nueva versión de la pregunta`}>
                      <QuestionEditor
                        initial={versionDraft}
                        subjects={subjects}
                        lockedSubjectId={detail.subject_id}
                        submitLabel={`Crear versión ${detail.version + 1}`}
                        onCancel={() => setVersionDraft(null)}
                        onSubmit={handleVersion}
                      />
                    </FormCard>
                  ) : (
                    <div>
                      <button
                        type="button"
                        className="btn btn-outline min-h-11 motion-reduce:transition-none"
                        onClick={() => setVersionDraft(draftFromQuestion(detail))}
                      >
                        Crear nueva versión
                      </button>
                      <p className="mt-2 text-sm text-base-content/70">
                        La versión actual no cambia; las evaluaciones ya asignadas conservan la
                        versión que usaron.
                      </p>
                    </div>
                  )
                ) : null}
              </div>
            ) : null}
          </div>
        </section>
      ) : null}

      <p className="text-xs text-base-content/60">
        El banco nunca escribe claves, PIN ni tokens en el almacenamiento del navegador.
      </p>
    </section>
  );
}
