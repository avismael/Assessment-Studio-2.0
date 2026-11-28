/**
 * Panel de estado: per-student technical status for one assignment, the group
 * CSV download and the distinction between absent, pending and zero.
 */

import { useCallback, useEffect, useId, useState } from "react";

import {
  attemptStatus,
  downloadGroupGrades,
  formatDateTime,
  formatPoints,
  listAssignmentPanel,
  listAssignments,
} from "./client";
import type { Assignment, PanelRow } from "./client";
import {
  EmptyState,
  ErrorAlert,
  LoadingBlock,
  NoteAlert,
  SectionHeading,
  StatusLine,
} from "./shared";

function pointsCell(row: PanelRow): string {
  if (row.earned_points !== null && row.max_points !== null) {
    return `${formatPoints(row.earned_points)} / ${formatPoints(row.max_points)}`;
  }
  if (row.status === "absent") return "Sin intento";
  if (row.status === "active") return "En curso";
  return "Sin nota todavía";
}

function scoreCell(row: PanelRow): string {
  return row.score === null ? "Sin nota" : row.score;
}

function contactCell(row: PanelRow): string {
  return formatDateTime(row.last_seen_at ?? row.submitted_at ?? row.started_at);
}

export function StatusPanel({
  tenantId,
  onOpenReview,
}: {
  tenantId: string;
  onOpenReview?: (attemptId: string) => void;
}) {
  const [assignments, setAssignments] = useState<Assignment[] | null>(null);
  const [assignmentsError, setAssignmentsError] = useState<unknown>(null);
  const [selectedId, setSelectedId] = useState("");
  const [revision, setRevision] = useState(0);

  const [rows, setRows] = useState<PanelRow[] | null>(null);
  const [rowsError, setRowsError] = useState<unknown>(null);

  const [csvBusy, setCsvBusy] = useState(false);
  const [csvError, setCsvError] = useState<unknown>(null);
  const [csvStatus, setCsvStatus] = useState<string | null>(null);
  const id = useId();

  useEffect(() => {
    let active = true;
    listAssignments(tenantId).then(
      (next) => {
        if (!active) return;
        setAssignments(next);
        setAssignmentsError(null);
        setSelectedId((current) =>
          next.some((assignment) => assignment.id === current) ? current : (next[0]?.id ?? ""),
        );
      },
      (caught: unknown) => {
        if (!active) return;
        setAssignmentsError(caught);
      },
    );
    return () => {
      active = false;
    };
  }, [tenantId, revision]);

  useEffect(() => {
    if (!selectedId) return;
    let active = true;
    listAssignmentPanel(tenantId, selectedId).then(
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
  }, [tenantId, selectedId, revision]);

  const reload = useCallback(() => {
    setRevision((current) => current + 1);
  }, []);

  const selected = (assignments ?? []).find((assignment) => assignment.id === selectedId) ?? null;
  const loadingAssignments = assignments === null && assignmentsError === null;

  async function downloadCsv() {
    if (!selected) return;
    setCsvError(null);
    setCsvStatus(null);
    setCsvBusy(true);
    try {
      const download = await downloadGroupGrades(tenantId, selected.group_id);
      const url = URL.createObjectURL(download.blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = download.filename;
      document.body.append(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setCsvStatus(`Descarga iniciada: ${download.filename}.`);
    } catch (caught) {
      setCsvError(caught);
    } finally {
      setCsvBusy(false);
    }
  }

  return (
    <section aria-labelledby="status-title" className="space-y-8">
      <SectionHeading id="status-title" title="Panel de estado">
        Estado técnico por estudiante para una asignación. Refleja el último contacto con el
        servidor y el avance del intento; no es una señal de fraude ni una inferencia de atención.
      </SectionHeading>

      <NoteAlert>
        Un intento no iniciado es <strong>ausente</strong>; una respuesta sin confirmar es{" "}
        <strong>pendiente</strong> y nunca se publica como cero. Una nota 0.00 solo aparece cuando
        existe una calificación confirmada.
      </NoteAlert>

      {assignmentsError ? <ErrorAlert error={assignmentsError} onRetry={reload} /> : null}
      {loadingAssignments ? <LoadingBlock label="Cargando asignaciones" /> : null}

      {(assignments ?? []).length === 0 && !loadingAssignments && !assignmentsError ? (
        <EmptyState>
          Todavía no hay asignaciones. Creá una en la sección Asignaciones para ver el panel.
        </EmptyState>
      ) : null}

      {(assignments ?? []).length > 0 ? (
        <div className="card border border-base-300 bg-base-100">
          <div className="card-body gap-4">
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div className="w-full sm:max-w-md">
                <label htmlFor={`${id}-assignment`} className="label">
                  Asignación
                </label>
                <select
                  id={`${id}-assignment`}
                  className="select min-h-11 w-full"
                  value={selectedId}
                  onChange={(event) => {
                    setRows(null);
                    setRowsError(null);
                    setCsvStatus(null);
                    setSelectedId(event.target.value);
                  }}
                >
                  {(assignments ?? []).map((assignment) => (
                    <option key={assignment.id} value={assignment.id}>
                      {assignment.code} · versión {assignment.version} ·{" "}
                      {formatDateTime(assignment.starts_at)}
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  className="btn min-h-11 motion-reduce:transition-none"
                  onClick={() => void downloadCsv()}
                  disabled={csvBusy || !selected}
                >
                  {csvBusy ? (
                    <span className="loading loading-spinner loading-sm" aria-hidden="true" />
                  ) : null}
                  Descargar CSV del grupo
                </button>
                <button
                  type="button"
                  className="btn btn-ghost min-h-11 motion-reduce:transition-none"
                  onClick={reload}
                >
                  Actualizar
                </button>
              </div>
            </div>

            <p className="text-sm text-base-content/70">
              El CSV se descarga con la sesión autenticada de personal; incluye pendientes y ausentes
              como estados separados.
            </p>

            {csvStatus ? <StatusLine>{csvStatus}</StatusLine> : null}
            {csvError ? <ErrorAlert error={csvError} /> : null}

            {rowsError ? (
              <ErrorAlert error={rowsError} onRetry={reload} />
            ) : rows === null ? (
              <LoadingBlock label="Cargando estado de los estudiantes" />
            ) : rows.length === 0 ? (
              <EmptyState>El grupo de esta asignación no tiene inscripciones.</EmptyState>
            ) : (
              <div className="overflow-x-auto">
                <table className="table">
                  <caption className="sr-only">
                    Estado técnico por estudiante de la asignación seleccionada
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">Estudiante</th>
                      <th scope="col">Estado</th>
                      <th scope="col">Último contacto</th>
                      <th scope="col">Puntos</th>
                      <th scope="col">Nota</th>
                      <th scope="col">Acciones</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row) => {
                      const state = attemptStatus(row.status);
                      const attemptId = row.attempt_id;
                      const reviewable =
                        attemptId !== null &&
                        ["submitted", "expired", "under_review", "graded"].includes(row.status);
                      return (
                        <tr key={row.student_id}>
                          <td>
                            <span className="block">
                              {row.first_name} {row.last_name}
                            </span>
                            <span className="block font-mono text-xs text-base-content/60">
                              {row.external_id}
                            </span>
                          </td>
                          <td>
                            <span className={`badge ${state.badge}`}>{state.label}</span>
                            <span className="mt-1 block text-xs text-base-content/70">
                              {state.detail}
                            </span>
                          </td>
                          <td>{contactCell(row)}</td>
                          <td>{pointsCell(row)}</td>
                          <td>{scoreCell(row)}</td>
                          <td>
                            {reviewable && attemptId && onOpenReview ? (
                              <button
                                type="button"
                                className="btn btn-sm min-h-11 motion-reduce:transition-none"
                                onClick={() => onOpenReview(attemptId)}
                                aria-label={`Ver revisión de ${row.first_name} ${row.last_name}`}
                              >
                                Ver revisión
                              </button>
                            ) : (
                              <span className="text-xs text-base-content/60">Sin acciones</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      ) : null}
    </section>
  );
}
