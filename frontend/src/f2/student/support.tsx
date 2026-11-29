/**
 * Student-facing support surfaces: the pause panel, the message inbox and the
 * technical-signal note.
 *
 * None of them scores, blocks or accuses. A pause is reversible and never loses
 * an answer; a message is informational and can be acknowledged; the signal note
 * explains that technical transitions are not proof of anything.
 */

import type { EventBufferState } from "../../f3/events";
import type { AttemptMessage } from "./client";
import { formatServerTime } from "./client";

function countLabel(count: number, singular: string, plural: string): string {
  return `${count} ${count === 1 ? singular : plural}`;
}

const SIGNAL_LABELS: Record<string, string> = {
  visibility_hidden: "pestaña oculta",
  visibility_visible: "pestaña visible",
  fullscreen_exit: "salida de pantalla completa",
  fullscreen_enter: "entrada a pantalla completa",
  heartbeat_missed: "latido perdido",
  network_lost: "red interrumpida",
  network_restored: "red restaurada",
};

export function PausePanel({
  pausedAt,
  deadlineAt,
  pendingCount,
  extraAttempts,
  busy,
  onCheckState,
}: {
  pausedAt: string | null;
  deadlineAt: string;
  pendingCount: number;
  extraAttempts: number;
  busy: boolean;
  onCheckState: () => void;
}) {
  return (
    <section
      role="alert"
      aria-labelledby="pause-heading"
      className="card border border-warning bg-base-100"
    >
      <div className="card-body gap-4 border-t-4 border-warning">
        <div className="space-y-1">
          <p className="badge badge-warning badge-soft">Pausa autorizada</p>
          <h3 id="pause-heading" className="text-xl font-semibold leading-snug">
            La evaluación está en pausa
          </h3>
        </div>
        <p className="leading-relaxed">
          {pausedAt
            ? `Tu docente pausó este intento el ${formatServerTime(pausedAt)}. `
            : "Tu docente pausó este intento. "}
          El tiempo en pausa no corre: el servidor ajusta el plazo cuando se reanude.
        </p>
        <p className="leading-relaxed">
          Tus respuestas quedan en cola: {pendingCount}. No se pierde nada y se envían solas al
          reanudar. No bloquees la salida de emergencia del equipo por esta pausa.
        </p>
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-sm">
          <dt className="font-semibold">Plazo del servidor</dt>
          <dd>{formatServerTime(deadlineAt)} (se corre el tiempo pausado)</dd>
          <dt className="font-semibold">Intentos adicionales</dt>
          <dd>{extraAttempts > 0 ? `${extraAttempts} autorizado(s)` : "Ninguno autorizado"}</dd>
        </dl>
        <div>
          <button
            type="button"
            className="btn min-h-11 motion-reduce:transition-none"
            disabled={busy}
            onClick={onCheckState}
          >
            {busy ? "Consultando…" : "Consultar estado"}
          </button>
        </div>
      </div>
    </section>
  );
}

export function MessageInbox({
  messages,
  busyId,
  error,
  onAcknowledge,
}: {
  messages: AttemptMessage[];
  busyId: string | null;
  error: string | null;
  onAcknowledge: (messageId: string) => void;
}) {
  if (messages.length === 0) return null;
  const unread = messages.filter((message) => message.acknowledged_at === null).length;

  return (
    <section aria-labelledby="inbox-heading" className="card border border-base-300 bg-base-100">
      <div className="card-body gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 id="inbox-heading" className="card-title text-lg">
            Mensajes de tu docente
          </h3>
          <span className="badge badge-ghost" role="status" aria-live="polite">
            {unread === 0 ? "Todo leído" : `${unread} sin leer`}
          </span>
        </div>
        {error ? (
          <div role="alert" className="alert alert-error alert-soft">
            <p>{error}</p>
          </div>
        ) : null}
        <ul className="space-y-3">
          {messages.map((message) => {
            const read = message.acknowledged_at !== null;
            return (
              <li key={message.id} className="rounded-box border border-base-300 p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-xs">{formatServerTime(message.created_at)}</p>
                  <span className={`badge ${read ? "badge-success" : "badge-warning"} badge-sm`}>
                    {read ? "Leído" : "Sin leer"}
                  </span>
                </div>
                <p className="mt-2 whitespace-pre-line break-words leading-relaxed">{message.body}</p>
                {read ? null : (
                  <button
                    type="button"
                    className="btn btn-sm mt-3 min-h-11 motion-reduce:transition-none"
                    disabled={busyId === message.id}
                    aria-label={`Confirmar lectura del mensaje de las ${formatServerTime(message.created_at)}`}
                    onClick={() => onAcknowledge(message.id)}
                  >
                    {busyId === message.id ? "Confirmando…" : "Confirmar lectura"}
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}

export function SignalsNote({ state }: { state: EventBufferState }) {
  return (
    <div className="space-y-2 text-sm leading-relaxed">
      {state.sent > 0 ? (
        <p role="status" aria-live="polite">
          {`Señales técnicas informadas: ${state.sent}. El servidor aceptó ${countLabel(
            state.accepted,
            "señal nueva",
            "señales nuevas",
          )} y descartó ${countLabel(state.duplicates, "duplicada", "duplicadas")}.`}
        </p>
      ) : null}
      {state.failed > 0 ? (
        <p className="text-base-content/80">
          {`Sin confirmar todavía: ${countLabel(state.queued, "señal en cola", "señales en cola")}.`}
        </p>
      ) : null}
      <details className="rounded-box border border-base-300 bg-base-100 p-3">
        <summary className="cursor-pointer font-medium">Qué se informa del equipo</summary>
        <div className="mt-3 space-y-2">
          <p>
            Se informa: {Object.values(SIGNAL_LABELS).join(", ")}. Son señales técnicas para
            ayudarte si algo falla; no son pruebas de fraude y no generan sanciones.
          </p>
          <p>
            No hay cámara, video ni biometría: el navegador no enciende la cámara ni envía
            imágenes.
          </p>
        </div>
      </details>
    </div>
  );
}
