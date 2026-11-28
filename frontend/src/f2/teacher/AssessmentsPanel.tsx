/**
 * Evaluaciones: draft assessments, immutable version publishing and a preview
 * that never contains answer keys (the API does not expose them for exam
 * versions).
 */

import { useCallback, useEffect, useId, useState } from "react";
import type { FormEvent } from "react";

import {
  canWrite,
  createAssessment,
  createAssessmentVersion,
  listAssessments,
  listQuestions,
  listSubjects,
  publishAssessmentVersion,
  questionTypeLabel,
  readAssessmentVersion,
  readQuestion,
} from "./client";
import type {
  AssessmentSummary,
  ExamVersion,
  QuestionSummary,
  Subject,
} from "./client";
import {
  EmptyState,
  ErrorAlert,
  FormCard,
  LoadingBlock,
  NoteAlert,
  SectionHeading,
  StatusLine,
} from "./shared";

interface ComposerItem {
  versionId: string;
  questionId: string;
  stem: string;
  type: string;
  maxPoints: string;
  questionPoints: string;
}

const MAX_POINTS = /^\d+(?:\.\d{1,2})?$/;

function versionStatus(status: string): { label: string; badge: string } {
  if (status === "published") return { label: "Publicada", badge: "badge-success" };
  return { label: "Borrador", badge: "badge-neutral" };
}

export function AssessmentsPanel({ tenantId, roles }: { tenantId: string; roles: string[] }) {
  const [assessments, setAssessments] = useState<AssessmentSummary[] | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [revision, setRevision] = useState(0);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [questions, setQuestions] = useState<QuestionSummary[]>([]);

  const [subjectId, setSubjectId] = useState("");
  const [name, setName] = useState("");
  const [createBusy, setCreateBusy] = useState(false);
  const [createError, setCreateError] = useState<unknown>(null);

  const [selectedId, setSelectedId] = useState("");
  const [versionNumber, setVersionNumber] = useState("");
  const [loaded, setLoaded] = useState<ExamVersion | null>(null);
  const [versionLoading, setVersionLoading] = useState(false);
  const [versionError, setVersionError] = useState<unknown>(null);

  const [items, setItems] = useState<ComposerItem[]>([]);
  const [addQuestionId, setAddQuestionId] = useState("");
  const [addMaxPoints, setAddMaxPoints] = useState("");
  const [instructions, setInstructions] = useState("");
  const [showScore, setShowScore] = useState(true);
  const [composerError, setComposerError] = useState<unknown>(null);
  const [composerBusy, setComposerBusy] = useState(false);

  const [publishConfirmed, setPublishConfirmed] = useState(false);
  const [publishBusy, setPublishBusy] = useState(false);
  const [publishError, setPublishError] = useState<unknown>(null);

  const [status, setStatus] = useState<string | null>(null);
  const id = useId();
  const writable = canWrite(roles);

  const selected = (assessments ?? []).find((entry) => entry.id === selectedId) ?? null;
  const subjectName = (value: string) => {
    const subject = subjects.find((candidate) => candidate.id === value);
    return subject ? `${subject.name} (${subject.code})` : value;
  };

  useEffect(() => {
    let active = true;
    listAssessments(tenantId).then(
      (next) => {
        if (!active) return;
        setAssessments(next);
        setLoadError(null);
      },
      (caught: unknown) => {
        if (active) setLoadError(caught);
      },
    );
    return () => {
      active = false;
    };
  }, [tenantId, revision]);

  useEffect(() => {
    let active = true;
    Promise.all([listSubjects(tenantId), listQuestions(tenantId)]).then(
      ([nextSubjects, nextQuestions]) => {
        if (!active) return;
        setSubjects(nextSubjects);
        setQuestions(nextQuestions);
        setSubjectId((current) =>
          nextSubjects.some((subject) => subject.id === current)
            ? current
            : (nextSubjects[0]?.id ?? ""),
        );
      },
      (caught: unknown) => {
        if (active) setLoadError(caught);
      },
    );
    return () => {
      active = false;
    };
  }, [tenantId]);

  const reload = useCallback(() => {
    setRevision((current) => current + 1);
  }, []);

  const loading = assessments === null && loadError === null;

  async function loadVersion(assessmentId: string, number: number) {
    setVersionLoading(true);
    setVersionError(null);
    try {
      const next = await readAssessmentVersion(tenantId, assessmentId, number);
      setLoaded(next);
    } catch (caught) {
      setLoaded(null);
      setVersionError(caught);
    } finally {
      setVersionLoading(false);
    }
  }

  async function openAssessment(assessment: AssessmentSummary) {
    setSelectedId(assessment.id);
    setLoaded(null);
    setVersionError(null);
    setItems([]);
    setStatus(null);
    setPublishConfirmed(false);
    if (assessment.latest_version === null) {
      setVersionNumber("");
      return;
    }
    setVersionNumber(String(assessment.latest_version));
    await loadVersion(assessment.id, assessment.latest_version);
  }

  async function submitVersionNumber(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedId) return;
    const number = Number(versionNumber);
    if (!Number.isInteger(number) || number < 1) {
      setVersionError({ code: null, message: "El número de versión debe ser un entero mayor que 0." });
      return;
    }
    await loadVersion(selectedId, number);
  }

  async function submitAssessment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setCreateError(null);
    setStatus(null);
    const cleanName = name.trim();
    if (!subjectId) {
      setCreateError({ code: null, message: "Elegí una materia." });
      return;
    }
    if (!cleanName) {
      setCreateError({ code: null, message: "Escribí el nombre de la evaluación." });
      return;
    }
    if (cleanName.length > 200) {
      setCreateError({ code: null, message: "El nombre admite hasta 200 caracteres." });
      return;
    }
    setCreateBusy(true);
    try {
      const created = await createAssessment(tenantId, { subject_id: subjectId, name: cleanName });
      setName("");
      setStatus(`Evaluación "${created.name}" creada como borrador sin versiones.`);
      reload();
      setSelectedId(created.id);
      setLoaded(null);
    } catch (caught) {
      setCreateError(caught);
    } finally {
      setCreateBusy(false);
    }
  }

  function addItem() {
    setComposerError(null);
    const question = questions.find((entry) => entry.id === addQuestionId);
    if (!question) {
      setComposerError({ code: null, message: "Elegí una pregunta del banco." });
      return;
    }
    const points = addMaxPoints.trim() || question.points;
    if (!MAX_POINTS.test(points) || Number(points) <= 0) {
      setComposerError({
        code: null,
        message: "Los puntos del ítem deben ser un decimal positivo de hasta dos decimales.",
      });
      return;
    }
    if (Number(points) > Number(question.points)) {
      setComposerError({
        code: null,
        message: `Los puntos del ítem no pueden superar los ${question.points} de la pregunta.`,
      });
      return;
    }
    setComposerBusy(true);
    readQuestion(tenantId, question.id).then(
      (detail) => {
        setComposerBusy(false);
        if (!detail.version_id) {
          setComposerError({
            code: null,
            message:
              "La API devolvió solo el resumen de esta pregunta. Necesitás una cuenta exclusivamente docente para autorar ítems de evaluación.",
          });
          return;
        }
        const versionId = detail.version_id;
        if (items.some((item) => item.versionId === versionId)) {
          setComposerError({ code: null, message: "Esa versión de la pregunta ya está en la lista." });
          return;
        }
        setItems((current) => [
          ...current,
          {
            versionId,
            questionId: detail.id,
            stem: detail.stem,
            type: detail.type,
            maxPoints: points,
            questionPoints: detail.points,
          },
        ]);
        setAddQuestionId("");
        setAddMaxPoints("");
      },
      (caught: unknown) => {
        setComposerBusy(false);
        setComposerError(caught);
      },
    );
  }

  function moveItem(index: number, direction: -1 | 1) {
    const target = index + direction;
    if (target < 0 || target >= items.length) return;
    const next = [...items];
    const [entry] = next.splice(index, 1);
    next.splice(target, 0, entry);
    setItems(next);
  }

  async function submitComposer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setComposerError(null);
    setStatus(null);
    if (!selectedId) {
      setComposerError({ code: null, message: "Abrí una evaluación antes de componer una versión." });
      return;
    }
    if (items.length === 0) {
      setComposerError({ code: null, message: "Agregá al menos un ítem a la versión." });
      return;
    }
    setComposerBusy(true);
    try {
      const created = await createAssessmentVersion(tenantId, selectedId, {
        blueprint: instructions.trim() ? { instructions: instructions.trim() } : {},
        feedback_policy: { show_score: showScore },
        items: items.map((item, index) => ({
          question_version_id: item.versionId,
          position: index,
          max_points: item.maxPoints,
        })),
      });
      setLoaded(created);
      setVersionNumber(String(created.version));
      setItems([]);
      setInstructions("");
      setStatus(`Versión ${created.version} creada como borrador. Revisá la vista previa antes de publicar.`);
      reload();
    } catch (caught) {
      setComposerError(caught);
    } finally {
      setComposerBusy(false);
    }
  }

  async function publish() {
    if (!loaded || !selectedId) return;
    setPublishError(null);
    setStatus(null);
    setPublishBusy(true);
    try {
      const published = await publishAssessmentVersion(tenantId, selectedId, loaded.version);
      setLoaded(published);
      setStatus(`Versión ${published.version} publicada. La publicación es irreversible.`);
      setPublishConfirmed(false);
      reload();
    } catch (caught) {
      setPublishError(caught);
    } finally {
      setPublishBusy(false);
    }
  }

  const statusBadge = loaded ? versionStatus(loaded.status) : null;
  const instructionsText =
    loaded && typeof loaded.blueprint.instructions === "string" ? loaded.blueprint.instructions : "";

  return (
    <section aria-labelledby="assessments-title" className="space-y-8">
      <SectionHeading id="assessments-title" title="Evaluaciones">
        Una evaluación es un borrador con versiones. Al publicar una versión queda congelada: los
        intentos ya iniciados conservan la versión que usaron y los cambios se hacen en una versión
        nueva.
      </SectionHeading>

      {status ? <StatusLine>{status}</StatusLine> : null}

      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
        <FormCard title="Nueva evaluación">
          {!writable ? (
            <NoteAlert>
              Tu rol permite consultar evaluaciones, pero crear borradores requiere docencia.
            </NoteAlert>
          ) : (
          <form noValidate onSubmit={submitAssessment} className="space-y-4">
            <div>
              <label htmlFor={`${id}-subject`} className="label">
                Materia
              </label>
              <select
                id={`${id}-subject`}
                className="select min-h-11 w-full"
                value={subjectId}
                onChange={(event) => setSubjectId(event.target.value)}
              >
                {subjects.length === 0 ? <option value="">Sin materias disponibles</option> : null}
                {subjects.map((subject) => (
                  <option key={subject.id} value={subject.id}>
                    {subject.name} ({subject.code})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor={`${id}-name`} className="label">
                Nombre de la evaluación
              </label>
              <input
                id={`${id}-name`}
                className="input min-h-11 w-full"
                value={name}
                maxLength={200}
                onChange={(event) => setName(event.target.value)}
              />
            </div>
            <button
              type="submit"
              className="btn btn-primary min-h-11 motion-reduce:transition-none"
              disabled={createBusy}
            >
              {createBusy ? (
                <span className="loading loading-spinner loading-sm" aria-hidden="true" />
              ) : null}
              Crear borrador
            </button>
            {createError ? <ErrorAlert error={createError} /> : null}
          </form>
          )}
        </FormCard>

        <section className="card border border-base-300 bg-base-100" aria-labelledby="assessments-list-title">
          <div className="card-body gap-4">
            <h3 id="assessments-list-title" className="card-title text-lg">
              Mis evaluaciones
            </h3>
            {loading ? (
              <LoadingBlock label="Cargando evaluaciones" />
            ) : loadError ? (
              <ErrorAlert error={loadError} onRetry={reload} />
            ) : (assessments ?? []).length === 0 ? (
              <EmptyState>Todavía no creaste evaluaciones. Empezá con el formulario.</EmptyState>
            ) : (
              <div className="overflow-x-auto">
                <table className="table">
                  <caption className="sr-only">Evaluaciones con su última versión y estado</caption>
                  <thead>
                    <tr>
                      <th scope="col">Nombre</th>
                      <th scope="col">Materia</th>
                      <th scope="col">Última versión</th>
                      <th scope="col">Estado</th>
                      <th scope="col">Acciones</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(assessments ?? []).map((assessment) => {
                      const badge = assessment.latest_status
                        ? versionStatus(assessment.latest_status)
                        : null;
                      return (
                        <tr key={assessment.id}>
                          <td>{assessment.name}</td>
                          <td>{subjectName(assessment.subject_id)}</td>
                          <td>{assessment.latest_version ?? "Sin versiones"}</td>
                          <td>
                            {badge ? (
                              <span className={`badge ${badge.badge}`}>{badge.label}</span>
                            ) : (
                              "Sin versiones"
                            )}
                          </td>
                          <td>
                            <button
                              type="button"
                              className="btn btn-sm min-h-11 motion-reduce:transition-none"
                              onClick={() => void openAssessment(assessment)}
                              aria-pressed={selectedId === assessment.id}
                            >
                              {selectedId === assessment.id ? "Abierta" : "Abrir"}
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </section>
      </div>

      {selected ? (
        <section aria-labelledby="version-title" className="card border border-base-300 bg-base-100">
          <div className="card-body gap-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h3 id="version-title" className="card-title text-lg">
                  {selected.name}
                </h3>
                <p className="text-sm text-base-content/70">
                  {subjectName(selected.subject_id)} · última versión:{" "}
                  {selected.latest_version ?? "sin versiones"}
                </p>
              </div>
              <form onSubmit={submitVersionNumber} className="flex flex-wrap items-end gap-3">
                <div>
                  <label htmlFor={`${id}-version`} className="label">
                    Número de versión
                  </label>
                  <input
                    id={`${id}-version`}
                    className="input min-h-11 w-28"
                    inputMode="numeric"
                    value={versionNumber}
                    onChange={(event) => setVersionNumber(event.target.value)}
                  />
                </div>
                <button type="submit" className="btn min-h-11 motion-reduce:transition-none">
                  Ver versión
                </button>
              </form>
            </div>

            {versionLoading ? <LoadingBlock label="Cargando versión" /> : null}
            {versionError ? <ErrorAlert error={versionError} /> : null}

            {loaded ? (
              <div className="space-y-5">
                <div className="flex flex-wrap items-center gap-3">
                  <span className="badge badge-outline">Versión {loaded.version}</span>
                  {statusBadge ? (
                    <span className={`badge ${statusBadge.badge}`}>{statusBadge.label}</span>
                  ) : null}
                  <span className="text-sm text-base-content/70">
                    {loaded.items.length} ítem(s) · publicada:{" "}
                    {loaded.published_at ? "sí" : "no"}
                  </span>
                </div>

                {instructionsText ? (
                  <div>
                    <h4 className="font-semibold">Instrucciones</h4>
                    <p className="mt-1 whitespace-pre-wrap">{instructionsText}</p>
                  </div>
                ) : null}

                <div>
                  <h4 className="font-semibold">Vista previa sin claves</h4>
                  <p className="text-sm text-base-content/70">
                    La vista previa no incluye la clave de respuestas: la API no la expone en las
                    versiones de evaluación.
                  </p>
                  {loaded.items.length === 0 ? (
                    <EmptyState>Esta versión todavía no tiene ítems.</EmptyState>
                  ) : (
                    <ol className="mt-3 space-y-3">
                      {[...loaded.items]
                        .sort((left, right) => left.position - right.position)
                        .map((item) => (
                          <li key={item.version_id} className="rounded-field border border-base-300 p-3">
                            <div className="flex flex-wrap items-baseline justify-between gap-2">
                              <span className="text-sm text-base-content/70">
                                Ítem {item.position + 1} · {questionTypeLabel(item.type)}
                              </span>
                              <span className="text-sm">
                                {item.max_points} puntos (máximo de la pregunta: {item.points})
                              </span>
                            </div>
                            <p className="mt-1 whitespace-pre-wrap break-words">{item.stem}</p>
                          </li>
                        ))}
                    </ol>
                  )}
                </div>

                {loaded.status === "published" ? (
                  <NoteAlert tone="success">
                    La versión {loaded.version} está publicada. No se puede modificar; para cambiarla,
                    componé una versión nueva.
                  </NoteAlert>
                ) : !writable ? (
                  <NoteAlert>
                    Publicar requiere docencia y ser dueño de la evaluación.
                  </NoteAlert>
                ) : (
                  <div className="space-y-3">
                    <NoteAlert tone="warning">
                      Publicar es irreversible. Después de publicar, la versión no se modifica; los
                      intentos quedan atados a ella.
                    </NoteAlert>
                    <label htmlFor={`${id}-publish-confirm`} className="flex min-h-11 items-center gap-3">
                      <input
                        id={`${id}-publish-confirm`}
                        type="checkbox"
                        className="checkbox checkbox-warning"
                        checked={publishConfirmed}
                        onChange={(event) => setPublishConfirmed(event.target.checked)}
                      />
                      <span>
                        Entiendo que publicar la versión {loaded.version} es irreversible.
                      </span>
                    </label>
                    <button
                      type="button"
                      className="btn btn-warning min-h-11 motion-reduce:transition-none"
                      disabled={!publishConfirmed || publishBusy}
                      onClick={() => void publish()}
                    >
                      {publishBusy ? (
                        <span className="loading loading-spinner loading-sm" aria-hidden="true" />
                      ) : null}
                      Publicar versión {loaded.version}
                    </button>
                    {publishError ? <ErrorAlert error={publishError} /> : null}
                  </div>
                )}
              </div>
            ) : null}
          </div>
        </section>
      ) : null}

      {writable ? (
      <FormCard title="Componer versión">
        <p className="text-sm leading-relaxed text-base-content/70">
          Elegí una evaluación de la lista, agregá ítems que referencian versiones del banco y creá la
          versión. El orden de la lista define las posiciones, que deben ser contiguas desde 0.
        </p>

        <form noValidate onSubmit={submitComposer} className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor={`${id}-assessment`} className="label">
                Evaluación abierta
              </label>
              <select
                id={`${id}-assessment`}
                className="select min-h-11 w-full"
                value={selectedId}
                onChange={(event) => {
                  const next = (assessments ?? []).find((entry) => entry.id === event.target.value);
                  if (next) void openAssessment(next);
                }}
              >
                <option value="">Elegí una evaluación</option>
                {(assessments ?? []).map((assessment) => (
                  <option key={assessment.id} value={assessment.id}>
                    {assessment.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor={`${id}-instructions`} className="label">
                Instrucciones para el estudiante (opcional)
              </label>
              <input
                id={`${id}-instructions`}
                className="input min-h-11 w-full"
                value={instructions}
                maxLength={2000}
                onChange={(event) => setInstructions(event.target.value)}
              />
            </div>
          </div>

          <label htmlFor={`${id}-show-score`} className="flex min-h-11 items-center gap-3">
            <input
              id={`${id}-show-score`}
              type="checkbox"
              className="checkbox"
              checked={showScore}
              onChange={(event) => setShowScore(event.target.checked)}
            />
            <span>Mostrar el puntaje al estudiante en la política de retroalimentación</span>
          </label>

          <div className="rounded-field border border-base-300 p-3">
            <h4 className="font-semibold">Agregar ítem</h4>
            <div className="mt-3 grid gap-3 sm:grid-cols-[minmax(0,1fr)_9rem_auto] sm:items-end">
              <div>
                <label htmlFor={`${id}-question`} className="label">
                  Pregunta del banco
                </label>
                <select
                  id={`${id}-question`}
                  className="select min-h-11 w-full"
                  value={addQuestionId}
                  onChange={(event) => {
                    const next = event.target.value;
                    setAddQuestionId(next);
                    const question = questions.find((entry) => entry.id === next);
                    setAddMaxPoints(question ? question.points : "");
                  }}
                >
                  <option value="">Elegí una pregunta</option>
                  {questions.map((question) => (
                    <option key={question.id} value={question.id}>
                      {question.stem.slice(0, 70)} · v{question.version} · {question.points} pts
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor={`${id}-max-points`} className="label">
                  Puntos del ítem
                </label>
                <input
                  id={`${id}-max-points`}
                  className="input min-h-11 w-full"
                  inputMode="decimal"
                  value={addMaxPoints}
                  onChange={(event) => setAddMaxPoints(event.target.value)}
                />
              </div>
              <button
                type="button"
                className="btn min-h-11 motion-reduce:transition-none"
                disabled={composerBusy || !addQuestionId}
                onClick={addItem}
              >
                Agregar
              </button>
            </div>
            <p className="mt-2 text-sm text-base-content/70">
              Los puntos del ítem no pueden superar los puntos de la pregunta y admiten dos decimales.
            </p>
          </div>

          {items.length === 0 ? (
            <EmptyState>La versión todavía no tiene ítems.</EmptyState>
          ) : (
            <div className="overflow-x-auto">
              <table className="table">
                <caption className="sr-only">Ítems de la versión en composición</caption>
                <thead>
                  <tr>
                    <th scope="col">Posición</th>
                    <th scope="col">Pregunta</th>
                    <th scope="col">Tipo</th>
                    <th scope="col">Puntos</th>
                    <th scope="col">Acciones</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((item, index) => (
                    <tr key={item.versionId}>
                      <td>{index}</td>
                      <td className="max-w-xs">
                        <span className="line-clamp-2">{item.stem}</span>
                      </td>
                      <td>{questionTypeLabel(item.type)}</td>
                      <td>
                        {item.maxPoints} / {item.questionPoints}
                      </td>
                      <td>
                        <div className="flex flex-wrap gap-2">
                          <button
                            type="button"
                            className="btn btn-sm min-h-11 motion-reduce:transition-none"
                            aria-label={`Subir ítem ${index + 1}`}
                            disabled={index === 0}
                            onClick={() => moveItem(index, -1)}
                          >
                            Subir
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm min-h-11 motion-reduce:transition-none"
                            aria-label={`Bajar ítem ${index + 1}`}
                            disabled={index === items.length - 1}
                            onClick={() => moveItem(index, 1)}
                          >
                            Bajar
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm min-h-11 motion-reduce:transition-none"
                            aria-label={`Quitar ítem ${index + 1}`}
                            onClick={() =>
                              setItems((current) => current.filter((_, position) => position !== index))
                            }
                          >
                            Quitar
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {composerError ? <ErrorAlert error={composerError} /> : null}

          <button
            type="submit"
            className="btn btn-primary min-h-11 motion-reduce:transition-none"
            disabled={composerBusy || items.length === 0}
          >
            {composerBusy ? (
              <span className="loading loading-spinner loading-sm" aria-hidden="true" />
            ) : null}
            Crear versión
          </button>
        </form>
      </FormCard>
      ) : null}

      <NoteAlert>
        Esta pantalla no muestra ni solicita claves de respuestas. Los errores del servidor se
        muestran con su código y un mensaje en español.
      </NoteAlert>
    </section>
  );
}
