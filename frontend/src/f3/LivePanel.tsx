/**
 * F3 live support panel.
 *
 * Mounted by the app shell at `/app/f3` inside an authenticated staff session.
 * It shows technical state per student (connection, progress, incidents, unread
 * messages), a per-attempt timeline and the audited commands.
 *
 * Camera, video, screen capture and biometrics do not exist here: the panel shows
 * states, never images, and a connection state is technical information rather
 * than a fraud signal.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import type { Session } from "../api";
import { roleLabel, tenantLabel, SYNTHETIC_WARNING } from "../demo";
import {
  LiveSocket,
  canCommand,
  canReadLive,
  connectionHint,
  connectionLabel,
  describeFrame,
  ensureLiveCsrf,
  formatClock,
  formatDateTime,
  frameAttempt,
  frameAttemptId,
  frameIncident,
  framePayloadRecord,
  listLiveAssignments,
  loadLiveSnapshot,
} from "./liveClient";
import type {
  LiveAttempt,
  LiveAssignment,
  LiveFrame,
  LiveSnapshot,
  LiveStatus,
} from "./liveClient";
import {
  ConnectionBadge,
  EmptyState,
  IncidentChips,
  LiveAlert,
  LoadingBlock,
  Note,
} from "./panelShared";
import { TimelineDrawer } from "./TimelineDrawer";

const STATUS_FILTERS: ReadonlyArray<{ value: string; label: string }> = [
  { value: "all", label: "Todos los estados" },
  { value: "active", label: "En curso" },
  { value: "submitted", label: "Entregado" },
  { value: "expired", label: "Expirado" },
  { value: "under_review", label: "En revisión" },
  { value: "graded", label: "Calificado" },
  { value: "absent", label: "Ausente" },
];

const CONNECTION_FILTERS: ReadonlyArray<{ value: string; label: string }> = [
  { value: "all", label: "Todas las conexiones" },
  { value: "connected", label: connectionLabel("connected") },
  { value: "stale", label: connectionLabel("stale") },
  { value: "offline", label: connectionLabel("offline") },
];

const statusLabels: Record<string, string> = {
  active: "En curso",
  submitted: "Entregado",
  expired: "Expirado",
  under_review: "En revisión",
  graded: "Calificado",
  absent: "Ausente",
};

const statusBadges: Record<string, string> = {
  active: "badge-info",
  submitted: "badge-info",
  expired: "badge-warning",
  under_review: "badge-secondary",
  graded: "badge-success",
  absent: "badge-neutral",
};

const liveStatusText: Record<LiveStatus, string> = {
  connecting: "Conectando…",
  open: "En vivo",
  reconnecting: "Reconectando…",
  revoked: "Acceso revocado",
  stopped: "Sin conexión en vivo",
};

function asRecord(value: unknown): Record<string, unknown> | null {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return null;
  return value as Record<string, unknown>;
}

function studentName(student: LiveAttempt["student"] | undefined): string {
  if (!student) return "Estudiante sin datos";
  return `${student.first_name} ${student.last_name}`.trim() || student.external_id;
}

/**
 * Applies one live frame to the snapshot. Duplicates never reach this function:
 * the socket drops repeated or older sequences before calling it. Every frame the
 * hub emits carries the attempt it changed, so the inline payload is authoritative
 * for progress, deadline, pause state and unread messages.
 */
function applyFrame(snapshot: LiveSnapshot, frame: LiveFrame): LiveSnapshot {
  const attemptId = frameAttemptId(frame);
  if (!attemptId) return snapshot;
  const attempts = [...snapshot.attempts];
  const index = attempts.findIndex((row) => row.attempt_id === attemptId);
  const inline = frameAttempt(frame);
  const existing = index >= 0 ? attempts[index] : null;

  if (existing === null && inline === null) return snapshot;
  let row: LiveAttempt =
    existing && inline ? { ...existing, ...inline } : (existing ?? (inline as LiveAttempt));

  switch (frame.type) {
    case "incident_open": {
      const { incident } = frameIncident(frame);
      if (incident) {
        row = {
          ...row,
          open_incidents: [
            ...row.open_incidents.filter((entry) => entry.kind !== incident.kind),
            incident,
          ],
        };
      }
      break;
    }
    case "incident_resolved": {
      const payload = framePayloadRecord(frame);
      const inlineIncident = asRecord(payload.incident);
      const kind =
        typeof inlineIncident?.kind === "string"
          ? inlineIncident.kind
          : typeof payload.kind === "string"
            ? payload.kind
            : null;
      if (kind !== null) {
        row = {
          ...row,
          open_incidents: row.open_incidents.filter((entry) => entry.kind !== kind),
        };
      }
      break;
    }
    case "message":
      if (!inline) row = { ...row, unread_messages: row.unread_messages + 1 };
      break;
    case "command": {
      const kind = framePayloadRecord(frame).kind;
      if (!inline && kind === "pause") {
        row = { ...row, paused: true, paused_at: frame.occurred_at ?? null };
      }
      if (!inline && kind === "resume") {
        row = { ...row, paused: false, paused_at: null };
      }
      break;
    }
    default:
      break;
  }

  if (index >= 0) attempts[index] = row;
  else attempts.unshift(row);
  return { ...snapshot, attempts };
}

export function LivePanel({ session }: { session: Session }) {
  const tenantId = session.tenant_id;
  const readAllowed = canReadLive(session.roles);
  const commandAllowed = canCommand(session.roles);

  const [boot, setBoot] = useState<"loading" | "ready" | "error">(() =>
    canReadLive(session.roles) ? "loading" : "ready",
  );
  const [bootError, setBootError] = useState<unknown>(null);
  const [bootAttempt, setBootAttempt] = useState(0);
  const [assignments, setAssignments] = useState<LiveAssignment[]>([]);
  const [assignmentId, setAssignmentId] = useState("");

  const [snapshot, setSnapshot] = useState<LiveSnapshot | null>(null);
  const [snapshotError, setSnapshotError] = useState<unknown>(null);
  const [liveStatus, setLiveStatus] = useState<LiveStatus>("connecting");
  const [notice, setNotice] = useState<string | null>(null);
  const [activity, setActivity] = useState<Array<{ text: string; at: string }>>([]);
  const [socketKey, setSocketKey] = useState(0);
  const [refreshing, setRefreshing] = useState(false);

  const [statusFilter, setStatusFilter] = useState("all");
  const [connectionFilter, setConnectionFilter] = useState("all");
  const [openAttemptId, setOpenAttemptId] = useState<string | null>(null);

  const snapshotRef = useRef<LiveSnapshot | null>(null);

  function setSnapshotState(next: LiveSnapshot | null) {
    snapshotRef.current = next;
    setSnapshot(next);
  }

  useEffect(() => {
    let active = true;
    if (!readAllowed) return;
    ensureLiveCsrf()
      .then(() => listLiveAssignments(tenantId))
      .then(
        (next) => {
          if (!active) return;
          setAssignments(next);
          setBootError(null);
          setBoot("ready");
          setAssignmentId((current) =>
            next.some((assignment) => assignment.id === current) ? current : (next[0]?.id ?? ""),
          );
        },
        (caught: unknown) => {
          if (!active) return;
          setBootError(caught);
          setBoot("error");
        },
      );
    return () => {
      active = false;
    };
  }, [tenantId, readAllowed, bootAttempt]);

  const refetch = useCallback(async () => {
    if (!assignmentId) return;
    setRefreshing(true);
    try {
      const next = await loadLiveSnapshot(tenantId, assignmentId);
      setSnapshotState(next);
      setSnapshotError(null);
    } catch (caught) {
      setSnapshotError(caught);
    } finally {
      setRefreshing(false);
    }
  }, [assignmentId, tenantId]);

  useEffect(() => {
    if (boot !== "ready" || !assignmentId) return;
    const socket = new LiveSocket(assignmentId, {
      onSnapshot: (next) => {
        setSnapshotState(next);
        setSnapshotError(null);
      },
      onFrame: (frame) => {
        const current = snapshotRef.current;
        const base: LiveSnapshot = current ?? { assignment: {}, attempts: [] };
        const entry = {
          text: describeFrame(frame, base.attempts),
          at: frame.occurred_at ?? new Date().toISOString(),
        };
        setActivity((log) => [entry, ...log].slice(0, 8));
        setSnapshotState(applyFrame(base, frame));
      },
      onGap: () => {
        setNotice("Estado reconstruido desde el servidor.");
        void refetch();
      },
      onRefetch: () => {
        void refetch();
      },
      onStatus: setLiveStatus,
    });
    socket.start();
    return () => socket.stop();
  }, [assignmentId, boot, socketKey, refetch]);

  function selectAssignment(next: string) {
    if (next === assignmentId) return;
    setSnapshotState(null);
    setSnapshotError(null);
    setNotice(null);
    setActivity([]);
    setOpenAttemptId(null);
    setLiveStatus("connecting");
    setAssignmentId(next);
  }

  function reconnect() {
    setNotice(null);
    setSnapshotError(null);
    setLiveStatus("connecting");
    setSocketKey((current) => current + 1);
  }

  if (!readAllowed) {
    return (
      <section className="space-y-4">
        <h1 className="text-3xl font-bold tracking-tight">Soporte en vivo</h1>
        <Note tone="warning">
          Tu rol no incluye lectura del panel en vivo. Docencia autora, administración, dirección y
          supervisión pueden consultarlo; dirección es solo lectura.
        </Note>
      </section>
    );
  }

  const attempts = snapshot?.attempts ?? [];
  const rows = attempts.filter(
    (row) =>
      (statusFilter === "all" || row.status === statusFilter) &&
      (connectionFilter === "all" || row.connection === connectionFilter),
  );
  const connectedCount = attempts.filter((row) => row.connection === "connected").length;
  const pausedCount = attempts.filter((row) => row.paused).length;
  const incidentCount = attempts.reduce((total, row) => total + row.open_incidents.length, 0);
  const drawerStudent = attempts.find((row) => row.attempt_id === openAttemptId);

  return (
    <section aria-labelledby="live-title" className="space-y-6">
      <header className="space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <span className="badge badge-outline">Fase 3 · vista previa</span>
            <h1 id="live-title" className="mt-3 text-3xl font-bold tracking-tight sm:text-4xl">
              Soporte en vivo
            </h1>
            <p className="mt-2 text-sm text-base-content/70">
              {tenantLabel(tenantId)} · {session.roles.map((role) => roleLabel(role)).join(" · ")}
            </p>
          </div>
          <div className="max-w-sm text-sm leading-relaxed text-base-content/70">
            Estado técnico de una asignación, con línea de tiempo y comandos auditados.
          </div>
        </div>

        <Note>
          La conexión es una señal técnica, no una prueba de fraude: una caída de red, un cambio de
          pestaña o salir de pantalla completa no sancionan a nadie.{" "}
          <span className="font-semibold">
            No hay cámara, video ni biometría en esta pantalla
          </span>
          : el panel muestra estados, no imágenes.
        </Note>
        <Note tone="warning">{SYNTHETIC_WARNING}</Note>
      </header>

      {bootError ? (
        <LiveAlert
          error={bootError}
          onRetry={() => {
            setBoot("loading");
            setBootAttempt((c) => c + 1);
          }}
        />
      ) : null}
      {boot === "loading" ? <LoadingBlock label="Preparando el panel en vivo" /> : null}

      {boot === "ready" && assignments.length === 0 ? (
        <EmptyState>
          Todavía no hay asignaciones en esta institución. Creá una en Asignaciones para supervisar
          sus intentos.
        </EmptyState>
      ) : null}

      {boot === "ready" && assignments.length > 0 ? (
        <div className="card border border-base-300 bg-base-100">
          <div className="card-body gap-4 border-t-4 border-primary">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <div className="space-y-1">
                <label className="label" htmlFor="f3-assignment">
                  Asignación
                </label>
                <select
                  id="f3-assignment"
                  className="select min-h-11 w-full"
                  value={assignmentId}
                  onChange={(event) => selectAssignment(event.target.value)}
                >
                  {assignments.map((assignment) => (
                    <option key={assignment.id} value={assignment.id}>
                      {`${assignment.code} · versión ${assignment.version} · ${formatDateTime(
                        assignment.starts_at,
                      )}`}
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1">
                <label className="label" htmlFor="f3-status">
                  Estado del intento
                </label>
                <select
                  id="f3-status"
                  className="select min-h-11 w-full"
                  value={statusFilter}
                  onChange={(event) => setStatusFilter(event.target.value)}
                >
                  {STATUS_FILTERS.map((filter) => (
                    <option key={filter.value} value={filter.value}>
                      {filter.label}
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1">
                <label className="label" htmlFor="f3-connection">
                  Conexión técnica
                </label>
                <select
                  id="f3-connection"
                  className="select min-h-11 w-full"
                  value={connectionFilter}
                  onChange={(event) => setConnectionFilter(event.target.value)}
                >
                  {CONNECTION_FILTERS.map((filter) => (
                    <option key={filter.value} value={filter.value}>
                      {filter.label}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="badge badge-ghost">{liveStatusText[liveStatus]}</span>
                <span className="badge badge-outline">{attempts.length} intentos</span>
                <span className="badge badge-outline">{connectedCount} en línea</span>
                <span className="badge badge-outline">{pausedCount} en pausa</span>
                <span className="badge badge-outline">{incidentCount} incidencias abiertas</span>
              </div>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  className="btn min-h-11 motion-reduce:transition-none"
                  disabled={refreshing}
                  onClick={() => void refetch()}
                >
                  {refreshing ? "Actualizando…" : "Actualizar"}
                </button>
                {liveStatus === "stopped" || liveStatus === "revoked" ? (
                  <button
                    type="button"
                    className="btn btn-outline min-h-11 motion-reduce:transition-none"
                    onClick={reconnect}
                  >
                    Reconectar
                  </button>
                ) : null}
              </div>
            </div>

            <p className="text-sm leading-relaxed">
              «Conectado» significa que el navegador del estudiante contactó el servidor hace menos
              de un minuto. Un estado «sin conexión» puede ser una red lenta o un equipo apagado: no
              es abandono ni fraude.
            </p>

            {liveStatus === "revoked" ? (
              <div role="alert" className="alert alert-error alert-soft">
                <p>
                  Tu acceso al panel en vivo fue revocado: la sesión o la membresía ya no es válida.
                  El panel se detuvo y no vuelve a conectar solo. El último estado visible queda en
                  solo lectura.
                </p>
              </div>
            ) : null}

            {liveStatus === "stopped" ? (
              <div role="alert" className="alert alert-warning alert-soft">
                <p>
                  No pudimos reconectar el panel en vivo. Revisá tu conexión y usá «Reconectar»: el
                  estado se reconstruye desde el servidor.
                </p>
              </div>
            ) : null}

            {notice ? (
              <p role="status" aria-live="polite" className="text-sm leading-relaxed">
                {notice}
              </p>
            ) : null}

            {snapshotError && liveStatus !== "revoked" ? (
              <LiveAlert error={snapshotError} onRetry={() => void refetch()} />
            ) : null}

            {snapshot === null ? (
              <LoadingBlock label="Cargando el estado en vivo" />
            ) : rows.length === 0 ? (
              <EmptyState>
                {attempts.length === 0
                  ? "La asignación todavía no tiene intentos."
                  : "Ningún intento coincide con los filtros elegidos."}
              </EmptyState>
            ) : (
              <div className="overflow-x-auto">
                <table className="table">
                  <caption className="sr-only">
                    Estado técnico en vivo por estudiante de la asignación seleccionada
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">Estudiante</th>
                      <th scope="col">Conexión</th>
                      <th scope="col">Contacto y plazo</th>
                      <th scope="col">Avance</th>
                      <th scope="col">Incidencias</th>
                      <th scope="col">Mensajes</th>
                      <th scope="col">Acciones</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row) => (
                      <tr key={row.attempt_id}>
                        <td>
                          <span className="block font-medium">{studentName(row.student)}</span>
                          <span className="block font-mono text-xs text-base-content/70">
                            {row.student?.external_id ?? "—"}
                          </span>
                          <span
                            className={`badge badge-sm mt-1 ${
                              statusBadges[row.status] ?? "badge-neutral"
                            }`}
                          >
                            {statusLabels[row.status] ?? row.status}
                          </span>
                        </td>
                        <td>
                          {row.status === "active" ? (
                            <>
                              <ConnectionBadge state={row.connection} />
                              {row.connection !== "connected" ? (
                                <span className="mt-1 block text-xs text-base-content/70">
                                  {connectionHint(row.connection)}
                                </span>
                              ) : null}
                            </>
                          ) : (
                            <span className="text-xs text-base-content/70">No aplica</span>
                          )}
                        </td>
                        <td className="whitespace-nowrap">
                          <span className="block text-xs text-base-content/70">
                            {`Último contacto: ${formatDateTime(row.last_seen_at)}`}
                          </span>
                          <span className="block">{`Plazo: ${formatDateTime(row.deadline_at)}`}</span>
                          {row.paused ? (
                            <span className="badge badge-warning badge-sm mt-1">En pausa</span>
                          ) : null}
                        </td>
                        <td>
                          <span className="block text-sm tabular-nums">
                            {`${row.answered} de ${row.total} respondidas`}
                          </span>
                          <progress
                            className="progress mt-1 w-24"
                            value={row.answered}
                            max={Math.max(row.total, 1)}
                            aria-hidden="true"
                          />
                        </td>
                        <td>
                          <IncidentChips incidents={row.open_incidents} />
                        </td>
                        <td>
                          {row.unread_messages > 0 ? (
                            <span className="badge badge-sm whitespace-nowrap badge-info">
                              {`${row.unread_messages} sin leer`}
                            </span>
                          ) : (
                            <span className="text-base-content/60">—</span>
                          )}
                        </td>
                        <td>
                          <button
                            type="button"
                            className="btn btn-sm min-h-11 whitespace-nowrap motion-reduce:transition-none"
                            aria-label={`Ver línea de tiempo de ${studentName(row.student)}`}
                            onClick={() => setOpenAttemptId(row.attempt_id)}
                          >
                            Ver
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {activity.length > 0 ? (
              <section aria-labelledby="live-activity" className="space-y-2 border-t border-base-300 pt-4">
                <h2 id="live-activity" className="text-base font-semibold">
                  Últimos eventos
                </h2>
                <ol className="space-y-1 text-sm leading-relaxed">
                  {activity.map((entry, index) => (
                    <li key={`${entry.at}-${index}`}>
                      <span className="font-mono text-xs">{formatClock(entry.at)}</span> {entry.text}
                    </li>
                  ))}
                </ol>
              </section>
            ) : null}
          </div>
        </div>
      ) : null}

      {openAttemptId ? (
        <TimelineDrawer
          key={openAttemptId}
          tenantId={tenantId}
          attemptId={openAttemptId}
          studentName={studentName(drawerStudent?.student)}
          canCommand={commandAllowed}
          onClose={() => setOpenAttemptId(null)}
          onChanged={() => void refetch()}
        />
      ) : null}
    </section>
  );
}
