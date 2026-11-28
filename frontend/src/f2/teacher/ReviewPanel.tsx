/**
 * Revisión: inspect a submitted attempt, grade its objective items and record
 * manual revisions (pending or confirmed) with a required rationale. The
 * previous revision is shown as an immutable history note.
 */

import { useEffect, useId, useState } from "react";
import type { FormEvent } from "react";

import {
  attemptStatus,
  canWrite,
  describeError,
  formatDateTime,
  gradeAnswer,
  gradeAttempt,
  listAssignmentPanel,
  listAssignments,
  readAttemptReview,
} from "./client";
import type {
  AttemptTotals,
  Assignment,
  ErrorParts,
  LatestGrade,
  PanelRow,
  ReviewItem,
  ReviewView,
} from "./client";
import { normalizeDecimal } from "./questionAuthoring";
import {
  EmptyState,
  ErrorAlert,
  LoadingBlock,
  NoteAlert,
  SectionHeading,
  StatusLine,
} from "./shared";

interface RevisionForm {
  status: "pending" | "confirmed";
  points: string;
  rationale: string;
}

interface Feedback {
  error: boolean;
  code?: string | null;
  text: string;
}

const DECIMAL = /^\d+(?:\.\d{1,2})?$/;

function defaultForm(item: ReviewItem): RevisionForm {
  const confirmed = item.latest?.status === "confirmed" && item.latest.points !== null;
  return {
    status: confirmed ? "confirmed" : "pending",
    points: confirmed ? (item.latest?.points ?? "") : "",
    rationale: "",
  };
}

function formatResponse(response: unknown): string {
  if (response === null || response === undefined) return "Sin respuesta guardada.";
  if (typeof response === "string") return response;
  if (typeof response === "number" || typeof response === "boolean") return String(response);
  try {
    return JSON.stringify(response, null, 2);
  } catch {
    return "Respuesta no legible.";
  }
}

function revisionLabel(revision: LatestGrade): string {
  const source = revision.source === "manual" ? "manual" : "objetiva";
  const points = revision.points === null ? "sin puntos" : `${revision.points} puntos`;
  return `${revision.status} · ${source} · ${points}`;
}

export function ReviewPanel({
  tenantId,
  roles,
  initialAttemptId,
}: {
  tenantId: string;
  roles: string[];
  initialAttemptId?: string;
}) {
  const [assignments, setAssignments] = useState<Assignment[] | null>(null);
  const [assignmentsError, setAssignmentsError] = useState<unknown>(null);
  const [assignmentId, setAssignmentId] = useState("");
  const [rows, setRows] = useState<PanelRow[] | null>(null);
  const [rowsError, setRowsError] = useState<unknown>(null);
  const [attemptId, setAttemptId] = useState(initialAttemptId ?? "");
  const [revision, setRevision] = useState(0);
  const [reviewRevision, setReviewRevision] = useState(0);

  const [review, setReview] = useState<ReviewView | null>(null);
  const [reviewError, setReviewError] = useState<unknown>(null);

  const [forms, setForms] = useState<Record<string, RevisionForm>>({});
  const [feedback, setFeedback] = useState<Record<string, Feedback>>({});
  const [history, setHistory] = useState<Record<string, LatestGrade>>({});
  const [busyItem, setBusyItem] = useState<string | null>(null);

  const [gradeBusy, setGradeBusy] = useState(false);
  const [gradeError, setGradeError] = useState<unknown>(null);
  const [gradeStatus, setGradeStatus] = useState<string | null>(null);
  const [totals, setTotals] = useState<AttemptTotals | null>(null);
  const id = useId();

  const writable = canWrite(roles);
  const loadingAssignments = assignments === null && assignmentsError === null;
  const reviewLoading = attemptId.length > 0 && review === null && reviewError === null;

  useEffect(() => {
    let active = true;
    listAssignments(tenantId).then(
      (next) => {
        if (!active) return;
        setAssignments(next);
        setAssignmentsError(null);
        setAssignmentId((current) =>
          next.some((assignment) => assignment.id === current) ? current : (next[0]?.id ?? ""),
        );
      },
      (caught: unknown) => {
        if (active) setAssignmentsError(caught);
      },
    );
    return () => {
      active = false;
    };
  }, [tenantId, revision]);

  useEffect(() => {
    if (!assignmentId) return;
    let active = true;
    listAssignmentPanel(tenantId, assignmentId).then(
      (next) => {
        if (!active) return;
        setRows(next);
        setRowsError(null);
      },
      (caught: unknown) => {
        if (!active) return;
        setRowsError(caught);
      },
    );
    return () => {
      active = false;
    };
  }, [tenantId, assignmentId, revision]);

  useEffect(() => {
    if (!attemptId) return;
    let active = true;
    readAttemptReview(tenantId, attemptId).then(
      (next) => {
        if (!active) return;
        setReview(next);
        setReviewError(null);
        setForms((current) => {
          const merged = { ...current };
          for (const item of next.items) {
            if (!merged[item.item_id]) merged[item.item_id] = defaultForm(item);
          }
          return merged;
        });
      },
      (caught: unknown) => {
        if (!active) return;
        setReview(null);
        setReviewError(caught);
      },
    );
    return () => {
      active = false;
    };
  }, [tenantId, attemptId, reviewRevision]);

  function reloadReview() {
    setReviewError(null);
    setReviewRevision((current) => current + 1);
  }

  function selectAttempt(next: string) {
    setAttemptId(next);
    setReview(null);
    setReviewError(null);
    setForms({});
    setFeedback({});
    setHistory({});
    setTotals(null);
    setGradeStatus(null);
    setGradeError(null);
  }

  function patchForm(item: ReviewItem, part: Partial<RevisionForm>) {
    setForms((current) => ({
      ...current,
      [item.item_id]: { ...(current[item.item_id] ?? defaultForm(item)), ...part },
    }));
  }

  async function autoGrade() {
    if (!review) return;
    setGradeError(null);
    setGradeStatus(null);
    setGradeBusy(true);
    try {
      const result = await gradeAttempt(tenantId, review.attempt_id);
      setTotals(result);
      setGradeStatus(
        result.score === null
          ? "Intento calificado. Todavía hay respuestas pendientes de confirmación."
          : `Intento calificado: ${result.earned_points} / ${result.max_points} puntos, nota ${result.score}.`,
      );
      reloadReview();
    } catch (caught) {
      setGradeError(caught);
    } finally {
      setGradeBusy(false);
    }
  }

  async function submitRevision(item: ReviewItem, event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!item.answer_id) return;
    const form = forms[item.item_id] ?? defaultForm(item);
    const rationale = form.rationale.trim();
    if (!rationale) {
      setFeedback((current) => ({
        ...current,
        [item.item_id]: {
          error: true,
          text: "Escribí el motivo de la revisión; queda registrado con el cambio.",
        },
      }));
      return;
    }
    let points: string | null = null;
    if (form.status === "confirmed") {
      const text = normalizeDecimal(form.points);
      if (!DECIMAL.test(text)) {
        setFeedback((current) => ({
          ...current,
          [item.item_id]: {
            error: true,
            text: "Los puntos confirmados deben ser un decimal de hasta dos decimales.",
          },
        }));
        return;
      }
      if (Number(text) > Number(item.max_points)) {
        setFeedback((current) => ({
          ...current,
          [item.item_id]: {
            error: true,
            text: `Los puntos no pueden superar el máximo del ítem (${item.max_points}).`,
          },
        }));
        return;
      }
      points = text;
    }

    setFeedback((current) => {
      const next = { ...current };
      delete next[item.item_id];
      return next;
    });
    setBusyItem(item.item_id);
    const previous = item.latest;
    try {
      const result = await gradeAnswer(tenantId, item.answer_id, {
        status: form.status,
        points,
        rationale,
      });
      setTotals(result.attempt);
      if (previous) {
        setHistory((current) => ({ ...current, [item.item_id]: previous }));
      }
      setFeedback((current) => ({
        ...current,
        [item.item_id]: {
          error: false,
          text:
            result.revision.status === "confirmed"
              ? `Revisión confirmada con ${result.revision.points} puntos. La revisión anterior queda intacta.`
              : "Revisión pendiente registrada sin puntos. La revisión anterior queda intacta.",
        },
      }));
      setForms((current) => ({
        ...current,
        [item.item_id]: {
          status: result.revision.status === "confirmed" ? "confirmed" : "pending",
          points: result.revision.points ?? "",
          rationale: "",
        },
      }));
      reloadReview();
    } catch (caught) {
      const parts: ErrorParts = describeError(caught);
      setFeedback((current) => ({
        ...current,
        [item.item_id]: { error: true, code: parts.code, text: parts.message },
      }));
    } finally {
      setBusyItem(null);
    }
  }

  const selectedAssignment =
    (assignments ?? []).find((assignment) => assignment.id === assignmentId) ?? null;
  const reviewState = review ? attemptStatus(review.status) : null;
  const reviewableRows = (rows ?? []).filter((row) => row.attempt_id !== null);

  return (
    <section aria-labelledby="review-title" className="space-y-8">
      <SectionHeading id="review-title" title="Revisión de intentos">
        Elegí una asignación y un intento entregado. Podés calificar automáticamente las respuestas
        objetivas y registrar una revisión manual con motivo; la revisión anterior nunca se
        sobrescribe.
      </SectionHeading>

      {!writable ? (
        <NoteAlert tone="warning">
          Tu rol puede consultar revisiones, pero registrar cambios de nota requiere docencia y ser
          dueño del grupo y de la evaluación.
        </NoteAlert>
      ) : null}

      {assignmentsError ? <ErrorAlert error={assignmentsError} onRetry={() => setRevision((n) => n + 1)} /> : null}
      {loadingAssignments ? <LoadingBlock label="Cargando asignaciones" /> : null}
      {(assignments ?? []).length === 0 && !loadingAssignments && !assignmentsError ? (
        <EmptyState>
          Todavía no hay asignaciones para revisar. Creá una en la sección Asignaciones.
        </EmptyState>
      ) : null}

      {(assignments ?? []).length > 0 ? (
        <div className="card border border-base-300 bg-base-100">
          <div className="card-body gap-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor={`${id}-assignment`} className="label">
                  Asignación
                </label>
                <select
                  id={`${id}-assignment`}
                  className="select min-h-11 w-full"
                  value={assignmentId}
                  onChange={(event) => {
                    setRows(null);
                    setRowsError(null);
                    selectAttempt("");
                    setAssignmentId(event.target.value);
                  }}
                >
                  {(assignments ?? []).map((assignment) => (
                    <option key={assignment.id} value={assignment.id}>
                      {assignment.code} · versión {assignment.version}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor={`${id}-attempt`} className="label">
                  Estudiante con intento
                </label>
                <select
                  id={`${id}-attempt`}
                  className="select min-h-11 w-full"
                  value={attemptId}
                  onChange={(event) => selectAttempt(event.target.value)}
                  disabled={rows === null}
                >
                  <option value="">
                    {rows === null ? "Cargando intentos…" : "Elegí un intento"}
                  </option>
                  {reviewableRows.map((row) => (
                    <option key={row.student_id} value={row.attempt_id ?? ""}>
                      {row.first_name} {row.last_name} · {attemptStatus(row.status).label}
                    </option>
                  ))}
                </select>
                {rowsError ? <ErrorAlert error={rowsError} /> : null}
                {rows !== null && reviewableRows.length === 0 ? (
                  <p className="label">Ningún estudiante tiene un intento iniciado en esta asignación.</p>
                ) : null}
              </div>
            </div>
            {selectedAssignment ? (
              <p className="text-sm text-base-content/70">
                Ventana hasta {formatDateTime(selectedAssignment.ends_at)} · duración{" "}
                {Math.round(selectedAssignment.duration_seconds / 60)} min ·{" "}
                {selectedAssignment.max_attempts} intento(s).
              </p>
            ) : null}
          </div>
        </div>
      ) : null}

      {reviewLoading ? <LoadingBlock label="Cargando revisión del intento" /> : null}
      {reviewError ? <ErrorAlert error={reviewError} onRetry={reloadReview} /> : null}

      {review ? (
        <div className="space-y-6">
          <div className="card border border-base-300 bg-base-100">
            <div className="card-body gap-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="card-title text-lg">Intento {review.attempt_id.slice(0, 8)}…</h3>
                  {reviewState ? (
                    <p className="text-sm text-base-content/70">
                      Estado: <span className={`badge ${reviewState.badge}`}>{reviewState.label}</span>{" "}
                      — {reviewState.detail}
                    </p>
                  ) : null}
                </div>
                <button
                  type="button"
                  className="btn btn-primary min-h-11 motion-reduce:transition-none"
                  onClick={() => void autoGrade()}
                  disabled={!writable || gradeBusy || review.status === "active"}
                >
                  {gradeBusy ? (
                    <span className="loading loading-spinner loading-sm" aria-hidden="true" />
                  ) : null}
                  Calificar respuestas objetivas
                </button>
              </div>

              {review.status === "active" ? (
                <NoteAlert tone="warning">
                  El intento todavía no fue entregado. La calificación se habilita después de la
                  entrega.
                </NoteAlert>
              ) : null}

              {gradeError ? <ErrorAlert error={gradeError} /> : null}
              {gradeStatus ? <StatusLine>{gradeStatus}</StatusLine> : null}

              {totals ? (
                <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
                  <div>
                    <dt className="font-semibold">Estado</dt>
                    <dd>{attemptStatus(totals.status).label}</dd>
                  </div>
                  <div>
                    <dt className="font-semibold">Puntos</dt>
                    <dd>
                      {totals.earned_points ?? "—"} / {totals.max_points ?? "—"}
                    </dd>
                  </div>
                  <div>
                    <dt className="font-semibold">Nota</dt>
                    <dd>{totals.score ?? "Sin nota"}</dd>
                  </div>
                  <div>
                    <dt className="font-semibold">Calificado</dt>
                    <dd>{formatDateTime(totals.graded_at)}</dd>
                  </div>
                </dl>
              ) : null}
            </div>
          </div>

          <ol className="space-y-4">
            {review.items.map((item, index) => {
              const form = forms[item.item_id] ?? defaultForm(item);
              const note = feedback[item.item_id];
              const previous = history[item.item_id];
              const radioName = `${id}-${item.item_id}-status`;
              return (
                <li key={item.item_id} className="card border border-base-300 bg-base-100">
                  <div className="card-body gap-4">
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <h4 className="text-lg font-semibold">Ítem {index + 1}</h4>
                      <span className="text-sm text-base-content/70">
                        Máximo {item.max_points} puntos
                      </span>
                    </div>
                    <p className="whitespace-pre-wrap break-words">{item.stem}</p>

                    <div>
                      <h5 className="font-semibold">Respuesta del estudiante</h5>
                      <pre className="mt-1 max-h-48 overflow-auto rounded-box bg-base-200 p-3 text-xs">
                        <code>{formatResponse(item.response)}</code>
                      </pre>
                    </div>

                    <div>
                      <h5 className="font-semibold">Calificación vigente</h5>
                      {item.latest ? (
                        <ul className="mt-1 space-y-1 text-sm">
                          <li>{revisionLabel(item.latest)}</li>
                          <li className="text-base-content/70">
                            Motivo: {item.latest.rationale ?? "sin motivo registrado"}
                          </li>
                          <li className="text-base-content/70">
                            Registrada: {formatDateTime(item.latest.created_at)}
                          </li>
                        </ul>
                      ) : (
                        <p className="mt-1 text-sm">Sin calificación registrada.</p>
                      )}
                    </div>

                    {previous ? (
                      <NoteAlert>
                        <p className="font-semibold">Revisión anterior (solo lectura)</p>
                        <p>{revisionLabel(previous)}</p>
                        <p>Motivo: {previous.rationale ?? "sin motivo registrado"}</p>
                        <p>Registrada: {formatDateTime(previous.created_at)}</p>
                        <p>
                          Queda intacta: cada cambio crea una revisión nueva y la nota vigente es la
                          última confirmada.
                        </p>
                      </NoteAlert>
                    ) : null}

                    {item.answer_id ? (
                      <form
                        noValidate
                        onSubmit={(event) => void submitRevision(item, event)}
                        className="space-y-4 rounded-field border border-base-300 p-3"
                      >
                        <fieldset className="space-y-3">
                          <legend className="font-semibold">Nueva revisión manual</legend>
                          <div className="flex flex-col gap-2 sm:flex-row sm:gap-6">
                            <label htmlFor={`${radioName}-pending`} className="flex min-h-11 items-center gap-3">
                              <input
                                id={`${radioName}-pending`}
                                type="radio"
                                name={radioName}
                                className="radio radio-primary"
                                checked={form.status === "pending"}
                                onChange={() => patchForm(item, { status: "pending", points: "" })}
                              />
                              <span>Pendiente (sin puntos)</span>
                            </label>
                            <label
                              htmlFor={`${radioName}-confirmed`}
                              className="flex min-h-11 items-center gap-3"
                            >
                              <input
                                id={`${radioName}-confirmed`}
                                type="radio"
                                name={radioName}
                                className="radio radio-primary"
                                checked={form.status === "confirmed"}
                                onChange={() => patchForm(item, { status: "confirmed" })}
                              />
                              <span>Confirmada (con puntos)</span>
                            </label>
                          </div>
                          <div className="max-w-xs">
                            <label htmlFor={`${radioName}-points`} className="label">
                              Puntos confirmados del ítem {index + 1}
                            </label>
                            <input
                              id={`${radioName}-points`}
                              className="input min-h-11 w-full"
                              inputMode="decimal"
                              value={form.points}
                              disabled={form.status === "pending"}
                              aria-describedby={`${radioName}-points-hint`}
                              onChange={(event) => patchForm(item, { points: event.target.value })}
                            />
                            <p id={`${radioName}-points-hint`} className="label">
                              Entre 0 y {item.max_points}, hasta dos decimales. Pendiente no lleva puntos.
                            </p>
                          </div>
                          <div>
                            <label htmlFor={`${radioName}-rationale`} className="label">
                              Motivo de la revisión del ítem {index + 1}
                            </label>
                            <textarea
                              id={`${radioName}-rationale`}
                              className="textarea min-h-20 w-full"
                              value={form.rationale}
                              maxLength={500}
                              required
                              onChange={(event) => patchForm(item, { rationale: event.target.value })}
                            />
                            <p className="label">Obligatorio; queda registrado con el cambio.</p>
                          </div>
                        </fieldset>

                        {note ? (
                          note.error ? (
                            <div role="alert" className="alert alert-error alert-soft">
                              <div className="min-w-0">
                                {note.code ? (
                                  <p className="font-mono text-xs font-semibold">{note.code}</p>
                                ) : null}
                                <p className="break-words">{note.text}</p>
                              </div>
                            </div>
                          ) : (
                            <div role="status" className="alert alert-success alert-soft">
                              <p>{note.text}</p>
                            </div>
                          )
                        ) : null}

                        <button
                          type="submit"
                          className="btn min-h-11 motion-reduce:transition-none"
                          disabled={!writable || busyItem === item.item_id}
                        >
                          {busyItem === item.item_id ? (
                            <span className="loading loading-spinner loading-sm" aria-hidden="true" />
                          ) : null}
                          Registrar revisión
                        </button>
                      </form>
                    ) : (
                      <NoteAlert>
                        El ítem no tiene una respuesta guardada, así que no hay una respuesta que
                        revisar.
                      </NoteAlert>
                    )}
                  </div>
                </li>
                );
              })}
          </ol>

          <NoteAlert>
            El endpoint de revisión devuelve la revisión vigente por respuesta. El historial completo
            queda en la base y no se expone en esta versión; esta pantalla muestra la revisión
            anterior cuando registrás un cambio.
          </NoteAlert>
        </div>
      ) : null}
    </section>
  );
}
