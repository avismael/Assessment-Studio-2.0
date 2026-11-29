/**
 * Timeline drawer for one attempt: incidents with explicit resolution, messages,
 * commands with actor and motive, and the command forms.
 *
 * Every command requires a motive, sends one Idempotency-Key generated per
 * submission attempt (reused on retry), and shows the audited result returned by
 * the server. Incident resolution is additive: it never changes a grade.
 */

import { useEffect, useId, useRef, useState } from "react";
import type { FormEvent } from "react";

import {
  COMMAND_OPTIONS,
  commandId,
  commandLabel,
  createIdempotencyKey,
  eventLabel,
  formatDateTime,
  loadTimeline,
  resolveIncident,
  sendCommand,
  severityLabel,
  shortId,
} from "./liveClient";
import type {
  AttemptTimeline,
  CommandKind,
  CommandInput,
  TimelineIncident,
  TimelineItem,
} from "./liveClient";
import { EmptyState, LiveAlert, LoadingBlock } from "./panelShared";

const MOTIVE_MAX = 500;
const NOTE_MAX = 500;
const EXTEND_MIN = 60;
const EXTEND_MAX = 3600;

function unansweredItems(timeline: AttemptTimeline | null): TimelineItem[] {
  if (!timeline) return [];
  const listed = timeline.attempt.unanswered_items;
  if (listed && listed.length > 0) {
    return listed.filter((item) => typeof item.question_version_id === "string");
  }
  const items = timeline.attempt.items ?? [];
  return items.filter(
    (item) => item.answered === false && typeof item.question_version_id === "string",
  );
}

function incidentNote(incident: TimelineIncident): string {
  return `${eventLabel(incident.kind)} · ${severityLabel(incident.severity)}`;
}

export function TimelineDrawer({
  tenantId,
  attemptId,
  studentName,
  canCommand,
  onClose,
  onChanged,
}: {
  tenantId: string;
  attemptId: string;
  studentName: string;
  canCommand: boolean;
  onClose: () => void;
  onChanged: () => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const headingId = useId();
  const formId = useId();

  const [timeline, setTimeline] = useState<AttemptTimeline | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const [kind, setKind] = useState<CommandKind>("pause");
  const [motive, setMotive] = useState("");
  const [messageBody, setMessageBody] = useState("");
  const [extendSeconds, setExtendSeconds] = useState("300");
  const [replaceItemId, setReplaceItemId] = useState("");

  const [busy, setBusy] = useState(false);
  const [submitError, setSubmitError] = useState<unknown>(null);
  const [ack, setAck] = useState<{ kind: string; commandId: string } | null>(null);
  const keyRef = useRef<string | null>(null);

  const [noteDrafts, setNoteDrafts] = useState<Record<string, string>>({});
  const [resolvingId, setResolvingId] = useState<string | null>(null);
  const [resolveError, setResolveError] = useState<unknown>(null);

  useEffect(() => {
    dialogRef.current?.showModal();
  }, []);

  useEffect(() => {
    let active = true;
    loadTimeline(tenantId, attemptId).then(
      (next) => {
        if (!active) return;
        setTimeline(next);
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
  }, [tenantId, attemptId, reloadKey]);

  const items = unansweredItems(timeline);
  const motiveValid = motive.trim().length >= 1 && motive.trim().length <= MOTIVE_MAX;
  const messageValid = kind !== "message" || messageBody.trim().length > 0;
  const extendValue = Number(extendSeconds);
  const extendValid =
    kind !== "extend" ||
    (Number.isFinite(extendValue) && extendValue >= EXTEND_MIN && extendValue <= EXTEND_MAX);
  const replaceValid = kind !== "replace_item" || replaceItemId !== "";
  const canSubmit = motiveValid && messageValid && extendValid && replaceValid && !busy;

  function buildPayload(): Record<string, unknown> {
    switch (kind) {
      case "message":
        return { body: messageBody.trim() };
      case "extend":
        return { seconds: Math.round(extendValue) };
      case "replace_item": {
        const item = items.find((entry) => entry.item_id === replaceItemId);
        return {
          item_id: replaceItemId,
          question_version_id: item?.question_version_id ?? null,
        };
      }
      default:
        return {};
    }
  }

  async function runCommand() {
    if (!canSubmit) return;
    const key = keyRef.current ?? createIdempotencyKey();
    keyRef.current = key;
    const input: CommandInput = { kind, motive: motive.trim(), payload: buildPayload() };
    setBusy(true);
    setSubmitError(null);
    setAck(null);
    try {
      const result = await sendCommand(tenantId, attemptId, input, key);
      keyRef.current = null;
      setAck({ kind: result.kind, commandId: commandId(result) });
      setMotive("");
      setMessageBody("");
      setReloadKey((current) => current + 1);
      onChanged();
    } catch (caught) {
      // The key stays in the ref so the retry reuses the same submission.
      setSubmitError(caught);
    } finally {
      setBusy(false);
    }
  }

  function handleCommandSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void runCommand();
  }

  async function submitResolution(incident: TimelineIncident) {
    const note = (noteDrafts[incident.id] ?? "").trim();
    if (note.length === 0 || note.length > NOTE_MAX) return;
    setResolvingId(incident.id);
    setResolveError(null);
    try {
      await resolveIncident(tenantId, incident.id, note);
      setNoteDrafts((current) => ({ ...current, [incident.id]: "" }));
      setReloadKey((current) => current + 1);
      onChanged();
    } catch (caught) {
      setResolveError(caught);
    } finally {
      setResolvingId(null);
    }
  }

  return (
    <dialog
      ref={dialogRef}
      className="modal modal-end"
      aria-labelledby={headingId}
      onClose={onClose}
    >
      <div className="modal-box max-w-2xl space-y-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 id={headingId} className="text-xl font-bold tracking-tight">
              Línea de tiempo
            </h2>
            <p className="mt-1 text-sm leading-relaxed">
              {studentName} · intento <span className="font-mono">{attemptId}</span>
            </p>
          </div>
          <button
            type="button"
            className="btn btn-sm min-h-11 motion-reduce:transition-none"
            onClick={() => dialogRef.current?.close()}
          >
            Cerrar
          </button>
        </div>

        {loadError ? <LiveAlert error={loadError} onRetry={() => setReloadKey((c) => c + 1)} /> : null}
        {timeline === null && loadError === null ? (
          <LoadingBlock label="Cargando la línea de tiempo" />
        ) : null}

        {timeline ? (
          <>
            <section aria-labelledby={`${headingId}-incidents`} className="space-y-3">
              <h3 id={`${headingId}-incidents`} className="text-lg font-semibold">
                Incidencias
              </h3>
              <p className="text-sm leading-relaxed">
                Las incidencias agrupan señales técnicas del navegador. Son informativas: no
                bloquean, no pausan y no califican.
              </p>
              {resolveError ? <LiveAlert error={resolveError} /> : null}
              {timeline.incidents.length === 0 ? (
                <EmptyState>Este intento no tiene incidencias registradas.</EmptyState>
              ) : (
                <ul className="space-y-3">
                  {timeline.incidents.map((incident) => {
                    const open = (incident.state ?? incident.status) !== "resolved";
                    return (
                      <li key={incident.id} className="rounded-box border border-base-300 p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="font-semibold">{incidentNote(incident)}</p>
                          <span
                            className={`badge badge-sm ${open ? "badge-warning" : "badge-success"}`}
                          >
                            {open ? "Abierta" : "Resuelta"}
                          </span>
                        </div>
                        <p className="mt-1 text-sm leading-relaxed">
                          {incident.occurrences} ocurrencia(s). Última:{" "}
                          {formatDateTime(incident.last_occurred_at)}.
                        </p>
                        {incident.resolution_note ? (
                          <p className="mt-1 text-sm leading-relaxed">
                            Nota: {incident.resolution_note}
                          </p>
                        ) : null}
                        {open && canCommand ? (
                          <div className="mt-3 space-y-2">
                            <label className="label" htmlFor={`${formId}-note-${incident.id}`}>
                              Nota de resolución
                            </label>
                            <input
                              id={`${formId}-note-${incident.id}`}
                              className="input w-full"
                              type="text"
                              maxLength={NOTE_MAX}
                              value={noteDrafts[incident.id] ?? ""}
                              aria-describedby={`${formId}-note-help-${incident.id}`}
                              onChange={(event) =>
                                setNoteDrafts((current) => ({
                                  ...current,
                                  [incident.id]: event.target.value,
                                }))
                              }
                            />
                            <p
                              id={`${formId}-note-help-${incident.id}`}
                              className="text-sm leading-relaxed"
                            >
                              La nota queda en la auditoría con tu usuario. Describe qué revisaste.
                            </p>
                            <button
                              type="button"
                              className="btn btn-sm min-h-11 motion-reduce:transition-none"
                              disabled={
                                resolvingId === incident.id ||
                                (noteDrafts[incident.id] ?? "").trim().length === 0
                              }
                              onClick={() => void submitResolution(incident)}
                            >
                              {resolvingId === incident.id ? "Resolviendo…" : "Resolver incidencia"}
                            </button>
                          </div>
                        ) : null}
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>

            <section aria-labelledby={`${headingId}-messages`} className="space-y-3">
              <h3 id={`${headingId}-messages`} className="text-lg font-semibold">
                Mensajes
              </h3>
              {timeline.messages.length === 0 ? (
                <EmptyState>No hay mensajes en este intento.</EmptyState>
              ) : (
                <ul className="space-y-3">
                  {timeline.messages.map((message) => (
                    <li key={message.id} className="rounded-box border border-base-300 p-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="text-xs">{formatDateTime(message.created_at)}</p>
                        <span className="badge badge-sm badge-ghost">
                          {message.acknowledged_at ? "Leído por el estudiante" : "Sin leer"}
                        </span>
                      </div>
                      <p className="mt-2 whitespace-pre-line break-words leading-relaxed">
                        {message.body}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section aria-labelledby={`${headingId}-commands`} className="space-y-3">
              <h3 id={`${headingId}-commands`} className="text-lg font-semibold">
                Comandos
              </h3>
              {timeline.commands.length === 0 ? (
                <EmptyState>No hay comandos registrados en este intento.</EmptyState>
              ) : (
                <ul className="divide-y divide-base-300">
                  {timeline.commands.map((command, index) => (
                    <li
                      key={commandId(command) || `command-${index}`}
                      className="py-3 first:pt-0 last:pb-0"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="font-semibold">{commandLabel(command.kind)}</p>
                        <span className="badge badge-sm badge-ghost">{command.status}</span>
                      </div>
                      <p className="mt-1 text-sm leading-relaxed">
                        Motivo: {command.motive?.trim() ? command.motive : "—"}
                      </p>
                      <p className="mt-1 text-xs">
                        Actor {shortId(command.actor_user_id)} ·{" "}
                        {formatDateTime(command.created_at ?? null)} · registro{" "}
                        {shortId(commandId(command))}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section aria-labelledby={`${headingId}-form`} className="space-y-3">
              <h3 id={`${headingId}-form`} className="text-lg font-semibold">
                Registrar comando
              </h3>
              {!canCommand ? (
                <p className="text-sm leading-relaxed">
                  Tu rol permite leer el panel, no aplicar comandos. Dirección es solo lectura; los
                  comandos pertenecen al docente autor, a administración y a supervisión.
                </p>
              ) : (
                <form className="space-y-3" onSubmit={handleCommandSubmit}>
                  <div className="space-y-1">
                    <label className="label" htmlFor={`${formId}-kind`}>
                      Tipo de comando
                    </label>
                    <select
                      id={`${formId}-kind`}
                      className="select min-h-11 w-full"
                      value={kind}
                      onChange={(event) => {
                        setKind(event.target.value as CommandKind);
                        // A different command is a different submission: the key
                        // of a failed attempt must not be reused for it.
                        keyRef.current = null;
                        setAck(null);
                        setSubmitError(null);
                      }}
                    >
                      {COMMAND_OPTIONS.map((option) => (
                        <option key={option.value} value={option.value}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                    <p className="text-sm leading-relaxed">
                      {COMMAND_OPTIONS.find((option) => option.value === kind)?.hint}
                    </p>
                  </div>

                  {kind === "message" ? (
                    <div className="space-y-1">
                      <label className="label" htmlFor={`${formId}-body`}>
                        Mensaje para el estudiante
                      </label>
                      <textarea
                        id={`${formId}-body`}
                        className="textarea w-full"
                        rows={3}
                        maxLength={1000}
                        value={messageBody}
                        onChange={(event) => setMessageBody(event.target.value)}
                      />
                    </div>
                  ) : null}

                  {kind === "extend" ? (
                    <div className="space-y-1">
                      <label className="label" htmlFor={`${formId}-seconds`}>
                        Segundos a extender
                      </label>
                      <input
                        id={`${formId}-seconds`}
                        className="input w-full"
                        type="number"
                        min={EXTEND_MIN}
                        max={EXTEND_MAX}
                        step={30}
                        value={extendSeconds}
                        aria-describedby={`${formId}-seconds-help`}
                        onChange={(event) => setExtendSeconds(event.target.value)}
                      />
                      <p id={`${formId}-seconds-help`} className="text-sm leading-relaxed">
                        Entre {EXTEND_MIN} y {EXTEND_MAX} segundos ({EXTEND_MIN / 60} a{" "}
                        {EXTEND_MAX / 60} minutos).
                      </p>
                    </div>
                  ) : null}

                  {kind === "replace_item" ? (
                    <div className="space-y-1">
                      <label className="label" htmlFor={`${formId}-item`}>
                        Ítem sin responder
                      </label>
                      {items.length === 0 ? (
                        <p className="text-sm leading-relaxed">
                          No hay ítems sin responder disponibles para reemplazar. Solo se reemplaza
                          un ítem que el estudiante todavía no respondió.
                        </p>
                      ) : (
                        <select
                          id={`${formId}-item`}
                          className="select min-h-11 w-full"
                          value={replaceItemId}
                          onChange={(event) => setReplaceItemId(event.target.value)}
                        >
                          <option value="">Elegí un ítem</option>
                          {items.map((item) => (
                            <option key={item.item_id} value={item.item_id}>
                              {`Pregunta ${(item.position ?? 0) + 1}${item.stem ? ` · ${item.stem}` : ""}`}
                            </option>
                          ))}
                        </select>
                      )}
                    </div>
                  ) : null}

                  <div className="space-y-1">
                    <label className="label" htmlFor={`${formId}-motive`}>
                      Motivo
                    </label>
                    <textarea
                      id={`${formId}-motive`}
                      className="textarea w-full"
                      rows={2}
                      maxLength={MOTIVE_MAX}
                      value={motive}
                      required
                      aria-describedby={`${formId}-motive-help`}
                      onChange={(event) => setMotive(event.target.value)}
                    />
                    <p id={`${formId}-motive-help`} className="text-sm leading-relaxed">
                      Obligatorio, hasta {MOTIVE_MAX} caracteres. Queda en la auditoría con tu
                      usuario y el resultado.
                    </p>
                  </div>

                  {submitError ? (
                    <div className="space-y-2">
                      <LiveAlert error={submitError} />
                      <button
                        type="button"
                        className="btn btn-sm min-h-11 motion-reduce:transition-none"
                        disabled={!canSubmit}
                        onClick={() => void runCommand()}
                      >
                        Reintentar envío
                      </button>
                    </div>
                  ) : null}

                  <div className="flex flex-wrap items-center gap-3">
                    <button type="submit" className="btn btn-primary min-h-11" disabled={!canSubmit}>
                      {busy ? "Enviando…" : "Registrar comando"}
                    </button>
                    <p className="text-sm leading-relaxed">
                      Se envía una Idempotency-Key por envío; si falla, el reintento reutiliza la
                      misma clave.
                    </p>
                  </div>

                  {ack ? (
                    <div role="status" className="alert alert-success alert-soft">
                      <p>
                        {`Comando aplicado: ${commandLabel(ack.kind)} · registro ${shortId(
                          ack.commandId,
                        )}. El resultado queda auditado.`}
                      </p>
                    </div>
                  ) : null}
                </form>
              )}
            </section>
          </>
        ) : null}
      </div>
      <form method="dialog" className="modal-backdrop">
        <button>Cerrar</button>
      </form>
    </dialog>
  );
}
