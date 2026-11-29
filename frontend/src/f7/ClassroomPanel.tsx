/**
 * F7 Classroom panel.
 *
 * Renders the adapter status (`GET .../classroom/status`) and, when the adapter
 * is configured, a two-step publication:
 *
 * 1. `POST .../classroom/publish` computes a server-side preview for the chosen
 *    course, task and assignment. The person sees exactly what the server
 *    resolved and confirms the IDs.
 * 2. `POST .../classroom/publish/{job_id}/confirm` applies that preview. The
 *    browser sends only the job id, so the confirmation cannot publish a
 *    different mapping than the one previewed.
 *
 * T12: `task_not_owned` (the task belongs to another OAuth project) is rendered
 * with its machine-readable code and the manual export alternative. This panel
 * never tries to modify a task it does not own and never handles a token.
 *
 * The parent mounts it inside the F4/F6 workspace or the F7 slice; it needs only
 * `session` and bootstraps its own CSRF token (`GET /auth/me`, memory only).
 */

import { useEffect, useState } from "react";
import { Link } from "react-router";

import type { Session } from "../api";
import { listAssignments } from "../f2/teacher/client";
import type { Assignment } from "../f2/teacher/client";
import {
  canPublishToClassroom,
  confirmClassroomPublication,
  describeClassroomError,
  ensureClassroomSession,
  prepareClassroomPreview,
  readClassroomStatus,
} from "./client";
import type { ClassroomPreview, ClassroomPublication, ClassroomStatus } from "./client";

const MANUAL_EXPORT_HREF = "/app/f6";

function ManualExport({ compact = false }: { compact?: boolean }) {
  return (
    <p className={compact ? "text-sm leading-relaxed" : "leading-relaxed"}>
      Mientras la integración no esté habilitada, podés publicar el enlace y las notas con la{" "}
      <Link to={MANUAL_EXPORT_HREF} className="link link-primary">
        exportación manual del libro de notas
      </Link>
      . Ese archivo no se envía a Classroom: lo subís desde la cuenta institucional autorizada.
    </p>
  );
}

function DisabledPanel({ status }: { status: ClassroomStatus }) {
  return (
    <div className="space-y-4">
      <div className="alert alert-warning alert-soft">
        <div className="min-w-0 space-y-2">
          <p className="font-semibold">La integración con Classroom está deshabilitada.</p>
          <p className="leading-relaxed">
            Publicar enlaces y notas requiere credenciales del proyecto y autorización
            institucional. Esta entrega no las incluye, no pide un flujo OAuth y no guarda tokens
            en el navegador. Las evaluaciones, las notas y la analítica siguen funcionando sin
            Classroom.
          </p>
          {status.reason ? <p className="text-sm leading-relaxed">{status.reason}</p> : null}
          <p className="text-sm">
            Adaptador informado por el servidor: <span className="font-mono">{status.provider}</span>
          </p>
        </div>
      </div>
      <ManualExport />
    </div>
  );
}

function MappingRow({ label, name, id }: { label: string; name: string; id: string | null }) {
  return (
    <>
      <dt className="font-semibold">{label}</dt>
      <dd className="break-words">
        {name}
        {id ? (
          <>
            {" "}
            <span className="break-all font-mono text-xs">({id})</span>
          </>
        ) : null}
      </dd>
    </>
  );
}

function PreviewCard({
  preview,
  busy,
  onConfirm,
}: {
  preview: ClassroomPreview;
  busy: boolean;
  onConfirm: () => void;
}) {
  const minutes =
    preview.expires_in_seconds === null ? null : Math.max(1, Math.round(preview.expires_in_seconds / 60));
  return (
    <section aria-labelledby="f7-classroom-preview" className="space-y-3">
      <h3 id="f7-classroom-preview" className="text-lg font-semibold">
        Vista previa de publicación
      </h3>
      <dl className="grid gap-x-4 gap-y-2 text-sm sm:grid-cols-[minmax(0,12rem)_minmax(0,1fr)]">
        <MappingRow
          label="Curso"
          name={preview.course?.name ?? "Sin curso informado"}
          id={preview.course?.id ?? null}
        />
        <MappingRow
          label="Tarea"
          name={preview.task?.title ?? "Sin tarea vinculada"}
          id={preview.task?.id ?? null}
        />
        <MappingRow
          label="Evaluación"
          name={preview.assignment?.code ?? "Sin evaluación informada"}
          id={preview.assignment?.id ?? null}
        />
        <dt className="font-semibold">Adaptador</dt>
        <dd className="break-all font-mono text-xs">{preview.provider}</dd>
      </dl>
      <div className="alert alert-info alert-soft">
        <p className="leading-relaxed">
          Todavía no se publicó nada. El servidor preparó esta vista previa
          {minutes === null ? "" : ` y la conserva ${minutes} minutos`}; confirmá para aplicarla.
          Las notas borrador se envían después desde el libro de notas, con su propia confirmación.
        </p>
      </div>
      <button
        type="button"
        className="btn btn-primary min-h-11 motion-reduce:transition-none"
        disabled={busy || preview.job_id === ""}
        onClick={onConfirm}
      >
        {busy ? "Confirmando…" : "Confirmar publicación"}
      </button>
    </section>
  );
}

function EnabledPanel({
  session,
  status,
  assignments,
  assignmentId,
  onAssignment,
  courseId,
  onCourseId,
  taskId,
  onTaskId,
  confirmedIds,
  onConfirmedIds,
  preview,
  previewBusy,
  confirmBusy,
  actionError,
  result,
  onPreview,
  onConfirm,
  onRetry,
}: {
  session: Session;
  status: ClassroomStatus;
  assignments: Assignment[];
  assignmentId: string;
  onAssignment: (id: string) => void;
  courseId: string;
  onCourseId: (value: string) => void;
  taskId: string;
  onTaskId: (value: string) => void;
  confirmedIds: boolean;
  onConfirmedIds: (value: boolean) => void;
  preview: ClassroomPreview | null;
  previewBusy: boolean;
  confirmBusy: boolean;
  actionError: unknown;
  result: ClassroomPublication | null;
  onPreview: () => void;
  onConfirm: () => void;
  onRetry: () => void;
}) {
  const allowed = canPublishToClassroom(session.roles);
  const errorParts = actionError ? describeClassroomError(actionError) : null;
  const canPrepare =
    allowed &&
    confirmedIds &&
    assignmentId !== "" &&
    courseId.trim() !== "" &&
    !previewBusy &&
    !confirmBusy;

  return (
    <div className="space-y-5">
      <div className="alert alert-info alert-soft">
        <p className="leading-relaxed">
          El adaptador está habilitado con el proveedor{" "}
          <span className="font-mono">{status.provider}</span>. Escribí los IDs del proyecto
          autorizado, prepará la vista previa y confirmá: hasta la confirmación no se publica nada.
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label className="label" htmlFor="f7-classroom-course">
            <span className="label-text font-medium">ID del curso de Classroom</span>
          </label>
          <input
            id="f7-classroom-course"
            className="input w-full"
            type="text"
            autoComplete="off"
            spellCheck={false}
            value={courseId}
            disabled={previewBusy || confirmBusy}
            onChange={(event) => onCourseId(event.target.value)}
          />
        </div>
        <div>
          <label className="label" htmlFor="f7-classroom-task">
            <span className="label-text font-medium">ID de la tarea (opcional)</span>
          </label>
          <input
            id="f7-classroom-task"
            className="input w-full"
            type="text"
            autoComplete="off"
            spellCheck={false}
            value={taskId}
            disabled={previewBusy || confirmBusy}
            onChange={(event) => onTaskId(event.target.value)}
          />
        </div>
        <div className="sm:col-span-2">
          <label className="label" htmlFor="f7-classroom-assignment">
            <span className="label-text font-medium">Evaluación a publicar</span>
          </label>
          <select
            id="f7-classroom-assignment"
            className="select w-full max-w-md"
            value={assignmentId}
            disabled={assignments.length === 0 || previewBusy || confirmBusy}
            onChange={(event) => onAssignment(event.target.value)}
          >
            {assignments.length === 0 ? (
              <option value="">No hay evaluaciones disponibles</option>
            ) : null}
            {assignments.map((entry) => (
              <option key={entry.id} value={entry.id}>
                {entry.code}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="form-control">
        <label className="label cursor-pointer items-start justify-start gap-3">
          <input
            type="checkbox"
            className="checkbox checkbox-primary"
            checked={confirmedIds}
            disabled={previewBusy || confirmBusy}
            onChange={(event) => onConfirmedIds(event.target.checked)}
          />
          <span className="label-text leading-relaxed">
            Confirmo que los IDs de curso y tarea corresponden al proyecto autorizado y que la
            evaluación elegida es la correcta.
          </span>
        </label>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          className="btn btn-outline min-h-11 motion-reduce:transition-none"
          disabled={!canPrepare}
          onClick={onPreview}
        >
          {previewBusy ? "Preparando…" : "Preparar vista previa"}
        </button>
        {!allowed ? (
          <p className="text-sm">Tu rol no permite publicar en Classroom.</p>
        ) : null}
      </div>

      {errorParts ? (
        <div role="alert" className="alert alert-error alert-soft">
          <div className="min-w-0 space-y-2">
            {errorParts.code ? (
              <p className="break-all font-mono text-xs font-semibold">{errorParts.code}</p>
            ) : null}
            <p className="break-words">{errorParts.message}</p>
            {errorParts.alternative === "manual_export" ? <ManualExport compact /> : null}
          </div>
          <button
            type="button"
            className="btn btn-sm min-h-11 motion-reduce:transition-none"
            onClick={onRetry}
          >
            Reintentar
          </button>
        </div>
      ) : null}

      {preview ? (
        <PreviewCard preview={preview} busy={confirmBusy} onConfirm={onConfirm} />
      ) : null}

      {result ? (
        result.published ? (
          <div role="status" className="alert alert-success alert-soft">
            <div className="min-w-0 space-y-1">
              <p className="font-semibold">
                El enlace se publicó y el servidor confirmó la operación.
              </p>
              {result.reference ? (
                <p className="break-all text-sm">Referencia: {result.reference}</p>
              ) : null}
              {result.published_at ? (
                <p className="text-sm">Hora del servidor: {result.published_at}</p>
              ) : null}
              <p className="text-sm leading-relaxed">
                Las notas borrador se envían desde el libro de notas con su propia confirmación; no
                se infieren ni se publican desde esta vista.
              </p>
            </div>
          </div>
        ) : (
          <div role="alert" className="alert alert-warning alert-soft">
            <p>
              El servidor no confirmó la publicación. No des la tarea por publicada: revisá la
              vista previa y reintentá, o usá la exportación manual.
            </p>
          </div>
        )
      ) : null}

      <ManualExport compact />
    </div>
  );
}

export function ClassroomPanel({ session }: { session: Session }) {
  const [attempt, setAttempt] = useState(0);
  const [load, setLoad] = useState<{
    key: string;
    status: ClassroomStatus | null;
    assignments: Assignment[];
    error: unknown;
  }>({ key: "", status: null, assignments: [], error: null });
  const [assignmentId, setAssignmentId] = useState("");
  const [courseId, setCourseId] = useState("");
  const [taskId, setTaskId] = useState("");
  const [confirmedIds, setConfirmedIds] = useState(false);
  const [preview, setPreview] = useState<ClassroomPreview | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [confirmBusy, setConfirmBusy] = useState(false);
  const [actionError, setActionError] = useState<unknown>(null);
  const [result, setResult] = useState<ClassroomPublication | null>(null);

  const requestKey = `${session.tenant_id}:${attempt}`;
  const settled = load.key === requestKey;
  const state: "loading" | "ready" | "error" = !settled
    ? "loading"
    : load.error
      ? "error"
      : "ready";
  const status = settled ? load.status : null;
  const statusError = settled ? load.error : null;
  const assignments = settled ? load.assignments : [];

  useEffect(() => {
    let active = true;
    ensureClassroomSession()
      .then(() => readClassroomStatus(session.tenant_id))
      .then(async (next) => {
        const rows = next.configured
          ? await listAssignments(session.tenant_id).catch(() => [] as Assignment[])
          : [];
        if (!active) return;
        setLoad({ key: requestKey, status: next, assignments: rows, error: null });
        setAssignmentId((current) =>
          rows.some((entry) => entry.id === current) ? current : (rows[0]?.id ?? ""),
        );
        setPreview(null);
        setResult(null);
        setActionError(null);
        setConfirmedIds(false);
      })
      .catch((caught: unknown) => {
        if (!active) return;
        setLoad({ key: requestKey, status: null, assignments: [], error: caught });
      });
    return () => {
      active = false;
    };
  }, [requestKey, session.tenant_id]);

  function resetOutcome() {
    setPreview(null);
    setResult(null);
    setActionError(null);
  }

  async function handlePreview() {
    if (!assignmentId || courseId.trim() === "" || !confirmedIds) return;
    setPreviewBusy(true);
    resetOutcome();
    try {
      const next = await prepareClassroomPreview(session.tenant_id, {
        assignmentId,
        courseId: courseId.trim(),
        taskId: taskId.trim(),
      });
      setPreview(next);
    } catch (caught) {
      setActionError(caught);
    } finally {
      setPreviewBusy(false);
    }
  }

  async function handleConfirm() {
    if (!preview) return;
    setConfirmBusy(true);
    setActionError(null);
    try {
      const next = await confirmClassroomPublication(session.tenant_id, preview.job_id);
      // The preview is consumed exactly once by the server: never offer it again.
      setPreview(null);
      setResult(next);
    } catch (caught) {
      setActionError(caught);
    } finally {
      setConfirmBusy(false);
    }
  }

  return (
    <section aria-labelledby="f7-classroom-status" className="space-y-4">
      <header className="space-y-2">
        <span className="badge badge-outline">Fase 7 · vista previa</span>
        <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">Classroom</h1>
        <p className="max-w-prose leading-relaxed">
          Integración opcional con Google Classroom. Se entrega deshabilitada: publicar exige
          credenciales del proyecto y autorización institucional, y nunca modifica tareas de otro
          proyecto.
        </p>
      </header>
      <div className="card border border-base-300 bg-base-100">
        <div className="card-body gap-5">
          <div className="flex flex-wrap items-center gap-2">
            <h2 id="f7-classroom-status" className="card-title">
              Estado de la integración
            </h2>
            {state === "ready" && status ? (
              <span className={`badge ${status.configured ? "badge-success" : "badge-warning"}`}>
                {status.configured ? "Habilitada" : "Deshabilitada"}
              </span>
            ) : null}
          </div>
          <p className="max-w-prose leading-relaxed">
            Classroom es un adaptador opcional: publica el enlace de la tarea en un curso del
            proyecto autorizado y nunca modifica tareas creadas por otro proyecto. El estado del
            adaptador requiere rol de administración; el servidor revalida cada operación.
          </p>

          {state === "loading" ? (
            <div aria-busy="true" aria-live="polite" className="space-y-3">
              <span className="sr-only">Consultando el estado de Classroom…</span>
              <div className="skeleton h-4 w-2/3" />
              <div className="skeleton h-4 w-1/2" />
              <div className="skeleton h-4 w-3/4" />
            </div>
          ) : null}

          {state === "error" && statusError ? (
            <div role="alert" className="alert alert-error alert-soft">
              <div className="min-w-0 space-y-2">
                {describeClassroomError(statusError).code ? (
                  <p className="break-all font-mono text-xs font-semibold">
                    {describeClassroomError(statusError).code}
                  </p>
                ) : null}
                <p className="break-words">{describeClassroomError(statusError).message}</p>
                <ManualExport compact />
              </div>
              <button
                type="button"
                className="btn btn-sm min-h-11 motion-reduce:transition-none"
                onClick={() => {
                  setActionError(null);
                  setAttempt((value) => value + 1);
                }}
              >
                Reintentar
              </button>
            </div>
          ) : null}

          {state === "ready" && status && !status.configured ? (
            <DisabledPanel status={status} />
          ) : null}

          {state === "ready" && status && status.configured ? (
            <EnabledPanel
              session={session}
              status={status}
              assignments={assignments}
              assignmentId={assignmentId}
              onAssignment={(value) => {
                setAssignmentId(value);
                resetOutcome();
              }}
              courseId={courseId}
              onCourseId={(value) => {
                setCourseId(value);
                resetOutcome();
              }}
              taskId={taskId}
              onTaskId={(value) => {
                setTaskId(value);
                resetOutcome();
              }}
              confirmedIds={confirmedIds}
              onConfirmedIds={setConfirmedIds}
              preview={preview}
              previewBusy={previewBusy}
              confirmBusy={confirmBusy}
              actionError={actionError}
              result={result}
              onPreview={() => void handlePreview()}
              onConfirm={() => void handleConfirm()}
              onRetry={() => {
                setActionError(null);
                setAttempt((value) => value + 1);
              }}
            />
          ) : null}
        </div>
      </div>
    </section>
  );
}
