/**
 * Asignaciones: create an assignment for a group over a published exam version,
 * list assignments and generate the one-time PIN table.
 *
 * PINs exist only in component state: they are never written to storage and
 * disappear when the block closes or the page reloads.
 */

import { useCallback, useEffect, useId, useState } from "react";
import type { FormEvent } from "react";

import {
  canWrite,
  createAssignment,
  formatCompactDateTime,
  formatDuration,
  listAssignments,
  listAssessments,
  listGroups,
  readAssessmentVersion,
  rotatePins,
} from "./client";
import type { Assignment, Group, PinRow } from "./client";
import { groupLabel } from "../../demo";
import {
  EmptyState,
  ErrorAlert,
  FormCard,
  LoadingBlock,
  NoteAlert,
  SectionHeading,
  StatusLine,
} from "./shared";

interface PublishedVersion {
  id: string;
  assessmentId: string;
  assessmentName: string;
  version: number;
}

const DECIMAL = /^\d+(?:\.\d{1,2})?$/;

function policyLabel(policy: Record<string, unknown>): string {
  const order = policy.order === "random" ? "Orden aleatorio" : "Orden fijo";
  const feedback = policy.feedback === "none" ? "sin retroalimentación" : "con puntaje";
  return `${order}, ${feedback}`;
}

export function AssignmentsPanel({ tenantId, roles }: { tenantId: string; roles: string[] }) {
  const [groups, setGroups] = useState<Group[] | null>(null);
  const [versions, setVersions] = useState<PublishedVersion[]>([]);
  const [assignments, setAssignments] = useState<Assignment[] | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [revision, setRevision] = useState(0);

  const [groupId, setGroupId] = useState("");
  const [examVersionId, setExamVersionId] = useState("");
  const [startsAt, setStartsAt] = useState("");
  const [endsAt, setEndsAt] = useState("");
  const [durationMinutes, setDurationMinutes] = useState("60");
  const [maxAttempts, setMaxAttempts] = useState("1");
  const [order, setOrder] = useState<"fixed" | "random">("fixed");
  const [feedback, setFeedback] = useState<"score" | "none">("score");
  const [createBusy, setCreateBusy] = useState(false);
  const [createError, setCreateError] = useState<unknown>(null);
  const [status, setStatus] = useState<string | null>(null);

  const [pinAssignmentId, setPinAssignmentId] = useState<string | null>(null);
  const [pinConfirmed, setPinConfirmed] = useState(false);
  const [pins, setPins] = useState<PinRow[] | null>(null);
  const [pinBusy, setPinBusy] = useState(false);
  const [pinError, setPinError] = useState<unknown>(null);
  const [copyStatus, setCopyStatus] = useState<string | null>(null);
  const id = useId();
  const writable = canWrite(roles);

  useEffect(() => {
    let active = true;
    Promise.all([listGroups(tenantId), listAssignments(tenantId), listAssessments(tenantId)]).then(
      async ([nextGroups, nextAssignments, assessments]) => {
        if (!active) return;
        setGroups(nextGroups);
        setAssignments(nextAssignments);
        setLoadError(null);
        setGroupId((current) =>
          nextGroups.some((group) => group.id === current) ? current : (nextGroups[0]?.id ?? ""),
        );

        const candidates = assessments.filter(
          (assessment) => assessment.latest_version !== null && assessment.latest_status === "published",
        );
        const resolved = await Promise.all(
          candidates.map(async (assessment): Promise<PublishedVersion | null> => {
            try {
              const version = await readAssessmentVersion(
                tenantId,
                assessment.id,
                assessment.latest_version ?? 1,
              );
              if (version.status !== "published") return null;
              return {
                id: version.id,
                assessmentId: version.assessment_id,
                assessmentName: version.assessment_name,
                version: version.version,
              };
            } catch {
              return null;
            }
          }),
        );
        if (!active) return;
        const available = resolved.filter((entry): entry is PublishedVersion => entry !== null);
        setVersions(available);
        setExamVersionId((current) =>
          available.some((entry) => entry.id === current) ? current : (available[0]?.id ?? ""),
        );
      },
      (caught: unknown) => {
        if (active) setLoadError(caught);
      },
    );
    return () => {
      active = false;
    };
  }, [tenantId, revision]);

  const reload = useCallback(() => {
    setRevision((current) => current + 1);
  }, []);

  const loading = assignments === null && loadError === null;

  const groupName = (value: string) => {
    const group = (groups ?? []).find((candidate) => candidate.id === value);
    return group ? groupLabel(group) : `Grupo ${value.slice(0, 8)}…`;
  };

  const versionName = (value: string) => {
    const version = versions.find((candidate) => candidate.id === value);
    return version
      ? `${version.assessmentName} · versión ${version.version}`
      : "Versión publicada anterior";
  };

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setCreateError(null);
    setStatus(null);
    if (!groupId) {
      setCreateError({ code: null, message: "Elegí un grupo." });
      return;
    }
    if (!examVersionId) {
      setCreateError({
        code: null,
        message: "Elegí una versión publicada. Si no aparece, publicá una versión en Evaluaciones.",
      });
      return;
    }
    if (!startsAt || !endsAt) {
      setCreateError({ code: null, message: "Completá el inicio y el cierre de la ventana." });
      return;
    }
    const start = new Date(startsAt);
    const end = new Date(endsAt);
    if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) {
      setCreateError({ code: null, message: "Las fechas de la ventana no son válidas." });
      return;
    }
    if (start.getTime() >= end.getTime()) {
      setCreateError({ code: null, message: "El cierre debe ser posterior al inicio." });
      return;
    }
    if (!DECIMAL.test(durationMinutes)) {
      setCreateError({ code: null, message: "La duración debe ser un número entero de minutos." });
      return;
    }
    const minutes = Number(durationMinutes);
    if (!Number.isInteger(minutes) || minutes < 1 || minutes > 1440) {
      setCreateError({ code: null, message: "La duración debe estar entre 1 y 1440 minutos." });
      return;
    }
    if (minutes * 60 > (end.getTime() - start.getTime()) / 1000) {
      setCreateError({
        code: null,
        message: "La duración no puede superar el largo de la ventana.",
      });
      return;
    }
    const attempts = Number(maxAttempts);
    if (!Number.isInteger(attempts) || attempts < 1 || attempts > 10) {
      setCreateError({ code: null, message: "Los intentos deben ser un entero entre 1 y 10." });
      return;
    }

    setCreateBusy(true);
    try {
      const created = await createAssignment(tenantId, {
        group_id: groupId,
        exam_version_id: examVersionId,
        starts_at: start.toISOString(),
        ends_at: end.toISOString(),
        duration_seconds: minutes * 60,
        max_attempts: attempts,
        policy: { order, feedback },
      });
      setStatus(`Asignación creada. Código para estudiantes: ${created.code}.`);
      setStartsAt("");
      setEndsAt("");
      reload();
    } catch (caught) {
      setCreateError(caught);
    } finally {
      setCreateBusy(false);
    }
  }

  function openPins(assignment: Assignment) {
    setPinAssignmentId(assignment.id);
    setPinConfirmed(false);
    setPins(null);
    setPinError(null);
    setCopyStatus(null);
  }

  function closePins() {
    setPinAssignmentId(null);
    setPinConfirmed(false);
    setPins(null);
    setPinError(null);
    setCopyStatus(null);
  }

  async function generatePins(assignmentId: string) {
    setPinError(null);
    setCopyStatus(null);
    setPinBusy(true);
    try {
      const generated = await rotatePins(tenantId, assignmentId);
      setPins(generated);
    } catch (caught) {
      setPinError(caught);
    } finally {
      setPinBusy(false);
    }
  }

  async function copyPins() {
    if (!pins) return;
    const header = "NIE\tEstudiante\tPIN";
    const body = pins.map((row) => `${row.external_id}\t${row.first_name} ${row.last_name}\t${row.pin}`);
    try {
      await navigator.clipboard.writeText([header, ...body].join("\n"));
      setCopyStatus("Tabla copiada al portapapeles.");
    } catch {
      setCopyStatus("No se pudo copiar automáticamente. Seleccioná la tabla y copiala.");
    }
  }

  const pinAssignment = (assignments ?? []).find((entry) => entry.id === pinAssignmentId) ?? null;

  return (
    <section aria-labelledby="assignments-title" className="space-y-8">
      <SectionHeading id="assignments-title" title="Asignaciones">
        Una asignación fija el grupo, la versión publicada, la ventana, la duración, los intentos y
        la política. El servidor valida el horario y fija el orden al iniciar cada intento.
      </SectionHeading>

      {status ? <StatusLine>{status}</StatusLine> : null}

      <div className={pins ? "print:hidden" : undefined}>
      <FormCard title="Nueva asignación">
        {!writable ? (
          <NoteAlert>
            Tu rol permite consultar asignaciones, pero crearlas y generar PIN requiere docencia.
          </NoteAlert>
        ) : null}
        {loadError ? <ErrorAlert error={loadError} onRetry={reload} /> : null}
        {loading ? (
          <LoadingBlock label="Cargando grupos y versiones" />
        ) : versions.length === 0 ? (
          <NoteAlert tone="warning">
            No hay versiones publicadas disponibles. Publicá una versión en Evaluaciones y volvé a
            esta sección. Solo se ofrecen las versiones publicadas más recientes de cada evaluación.
          </NoteAlert>
        ) : null}

        {writable ? (
        <form noValidate onSubmit={submit} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor={`${id}-group`} className="label">
                Grupo
              </label>
              <select
                id={`${id}-group`}
                className="select min-h-11 w-full"
                value={groupId}
                onChange={(event) => setGroupId(event.target.value)}
              >
                {(groups ?? []).length === 0 ? <option value="">Sin grupos disponibles</option> : null}
                {(groups ?? []).map((group) => (
                  <option key={group.id} value={group.id}>
                    {groupLabel(group)}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor={`${id}-version`} className="label">
                Versión publicada de la evaluación
              </label>
              <select
                id={`${id}-version`}
                className="select min-h-11 w-full"
                value={examVersionId}
                onChange={(event) => setExamVersionId(event.target.value)}
              >
                {versions.length === 0 ? <option value="">Sin versiones publicadas</option> : null}
                {versions.map((version) => (
                  <option key={version.id} value={version.id}>
                    {version.assessmentName} · versión {version.version}
                  </option>
                ))}
              </select>
              <p className="label">
                Solo se ofrecen las versiones publicadas más recientes de cada evaluación.
              </p>
            </div>
            <div>
              <label htmlFor={`${id}-starts`} className="label">
                Inicio de la ventana
              </label>
              <input
                id={`${id}-starts`}
                type="datetime-local"
                className="input min-h-11 w-full"
                value={startsAt}
                onChange={(event) => setStartsAt(event.target.value)}
              />
            </div>
            <div>
              <label htmlFor={`${id}-ends`} className="label">
                Cierre de la ventana
              </label>
              <input
                id={`${id}-ends`}
                type="datetime-local"
                className="input min-h-11 w-full"
                value={endsAt}
                onChange={(event) => setEndsAt(event.target.value)}
              />
            </div>
            <div>
              <label htmlFor={`${id}-duration`} className="label">
                Duración (minutos)
              </label>
              <input
                id={`${id}-duration`}
                className="input min-h-11 w-full"
                inputMode="numeric"
                value={durationMinutes}
                onChange={(event) => setDurationMinutes(event.target.value)}
              />
              <p className="label">Entre 1 y 1440 minutos; no puede superar la ventana.</p>
            </div>
            <div>
              <label htmlFor={`${id}-attempts`} className="label">
                Intentos máximos
              </label>
              <select
                id={`${id}-attempts`}
                className="select min-h-11 w-full"
                value={maxAttempts}
                onChange={(event) => setMaxAttempts(event.target.value)}
              >
                {[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((attempt) => (
                  <option key={attempt} value={String(attempt)}>
                    {attempt}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor={`${id}-order`} className="label">
                Orden de los ítems
              </label>
              <select
                id={`${id}-order`}
                className="select min-h-11 w-full"
                value={order}
                onChange={(event) => setOrder(event.target.value as "fixed" | "random")}
              >
                <option value="fixed">Orden fijo de la versión</option>
                <option value="random">Orden aleatorio por intento</option>
              </select>
            </div>
            <div>
              <label htmlFor={`${id}-feedback`} className="label">
                Retroalimentación
              </label>
              <select
                id={`${id}-feedback`}
                className="select min-h-11 w-full"
                value={feedback}
                onChange={(event) => setFeedback(event.target.value as "score" | "none")}
              >
                <option value="score">Mostrar puntaje al estudiante</option>
                <option value="none">Sin retroalimentación en la ventana</option>
              </select>
            </div>
          </div>

          <button
            type="submit"
            className="btn btn-primary min-h-11 motion-reduce:transition-none"
            disabled={createBusy || versions.length === 0 || (groups ?? []).length === 0}
          >
            {createBusy ? <span className="loading loading-spinner loading-sm" aria-hidden="true" /> : null}
            Crear asignación
          </button>
          {createError ? <ErrorAlert error={createError} /> : null}
        </form>
        ) : null}
      </FormCard>
      </div>

      <section
        className={`card border border-base-300 bg-base-100${pins ? " print:hidden" : ""}`}
        aria-labelledby="assignments-list-title"
      >
        <div className="card-body gap-4">
          <h3 id="assignments-list-title" className="card-title text-lg">
            Asignaciones activas
          </h3>
          {loading ? (
            <LoadingBlock label="Cargando asignaciones" />
          ) : loadError ? (
            <ErrorAlert error={loadError} onRetry={reload} />
          ) : (assignments ?? []).length === 0 ? (
            <EmptyState>Todavía no hay asignaciones. Creá la primera con el formulario.</EmptyState>
          ) : (
            <div className="overflow-x-auto">
              <table className="table">
                <caption className="sr-only">
                  Asignaciones con grupo, código, ventana, duración, intentos y política
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Evaluación</th>
                    <th scope="col">Grupo</th>
                    <th scope="col">Código</th>
                    <th scope="col">Ventana</th>
                    <th scope="col">Duración</th>
                    <th scope="col">Intentos</th>
                    <th scope="col">Política</th>
                    <th scope="col">Acciones</th>
                  </tr>
                </thead>
                <tbody>
                  {(assignments ?? []).map((assignment) => (
                    <tr key={assignment.id}>
                      <td>
                        <span className="block">{versionName(assignment.exam_version_id)}</span>
                        <span className="block text-xs text-base-content/60">
                          versión {assignment.version} del examen
                        </span>
                      </td>
                      <td className="whitespace-nowrap">{groupName(assignment.group_id)}</td>
                      <td className="font-mono">{assignment.code}</td>
                      <td className="whitespace-nowrap">
                        <span className="block">{formatCompactDateTime(assignment.starts_at)}</span>
                        <span className="block text-xs text-base-content/60">
                          hasta {formatCompactDateTime(assignment.ends_at)}
                        </span>
                      </td>
                      <td className="whitespace-nowrap">{formatDuration(assignment.duration_seconds)}</td>
                      <td>{assignment.max_attempts}</td>
                      <td>{policyLabel(assignment.policy)}</td>
                      <td>
                        {writable ? (
                          <button
                            type="button"
                            className="btn btn-sm min-h-11 motion-reduce:transition-none"
                            aria-expanded={pinAssignmentId === assignment.id}
                            aria-controls={`${id}-pins-${assignment.id}`}
                            onClick={() => openPins(assignment)}
                          >
                            PIN de la nómina
                          </button>
                        ) : (
                          <span className="text-xs text-base-content/60">Solo docencia</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>

      {pinAssignment ? (
        <section
          id={`${id}-pins-${pinAssignment.id}`}
          aria-labelledby="pin-title"
          className="card border border-base-300 bg-base-100"
        >
          <div className="card-body gap-4">
            <h3 id="pin-title" className="card-title text-lg">
              PIN individual por inscripción
            </h3>
            <p className="text-sm leading-relaxed text-base-content/70">
              Asignación {pinAssignment.code} · {groupName(pinAssignment.group_id)}. Cada estudiante
              recibe un PIN propio, además del código y su NIE.
            </p>

            {pins === null ? (
              <div className="space-y-3 print:hidden">
                <NoteAlert tone="warning">
                  Los PIN se muestran una sola vez. Al generarlos, los PIN anteriores dejan de
                  funcionar y se revocan las sesiones de acceso ya emitidas.
                </NoteAlert>
                <label htmlFor={`${id}-pin-confirm`} className="flex min-h-11 items-center gap-3">
                  <input
                    id={`${id}-pin-confirm`}
                    type="checkbox"
                    className="checkbox checkbox-warning"
                    checked={pinConfirmed}
                    onChange={(event) => setPinConfirmed(event.target.checked)}
                  />
                  <span>Entiendo que los PIN anteriores dejarán de funcionar.</span>
                </label>
                <div className="flex flex-wrap gap-3">
                  <button
                    type="button"
                    className="btn btn-primary min-h-11 motion-reduce:transition-none"
                    disabled={!pinConfirmed || pinBusy}
                    onClick={() => void generatePins(pinAssignment.id)}
                  >
                    {pinBusy ? (
                      <span className="loading loading-spinner loading-sm" aria-hidden="true" />
                    ) : null}
                    Generar PIN
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost min-h-11 motion-reduce:transition-none"
                    onClick={closePins}
                  >
                    Cerrar
                  </button>
                </div>
                {pinError ? <ErrorAlert error={pinError} /> : null}
              </div>
            ) : (
              <div className="space-y-4">
                <NoteAlert tone="warning">
                  Anotá o imprimí los PIN ahora. Esta tabla no se vuelve a mostrar: si la cerrás, hay
                  que generar PIN nuevos. No se guardan en el navegador.
                </NoteAlert>

                {pins.length === 0 ? (
                  <EmptyState>El grupo no tiene inscripciones para generar PIN.</EmptyState>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="table">
                      <caption className="sr-only">
                        PIN por inscripción de la asignación {pinAssignment.code}; se muestra una
                        sola vez
                      </caption>
                      <thead>
                        <tr>
                          <th scope="col">NIE</th>
                          <th scope="col">Estudiante</th>
                          <th scope="col">PIN</th>
                        </tr>
                      </thead>
                      <tbody>
                        {pins.map((row) => (
                          <tr key={row.student_id}>
                            <td className="font-mono">{row.external_id}</td>
                            <td>
                              {row.first_name} {row.last_name}
                            </td>
                            <td className="font-mono font-semibold tracking-wider">{row.pin}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                <div className="flex flex-wrap items-center gap-3 print:hidden">
                  <button
                    type="button"
                    className="btn min-h-11 motion-reduce:transition-none"
                    onClick={() => void copyPins()}
                  >
                    Copiar tabla
                  </button>
                  <button
                    type="button"
                    className="btn min-h-11 motion-reduce:transition-none"
                    onClick={() => window.print()}
                  >
                    Imprimir PIN
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost min-h-11 motion-reduce:transition-none"
                    onClick={closePins}
                  >
                    Cerrar y ocultar PIN
                  </button>
                  {copyStatus ? (
                    <span role="status" className="text-sm">
                      {copyStatus}
                    </span>
                  ) : null}
                </div>
              </div>
            )}
          </div>
        </section>
      ) : null}

      <div className="print:hidden">
        <NoteAlert>
          El PIN es individual y no se reutiliza el NIE como secreto. El código de la asignación no
          autentica por sí solo: el servidor exige código, NIE y PIN vigentes.
        </NoteAlert>
      </div>
    </section>
  );
}
