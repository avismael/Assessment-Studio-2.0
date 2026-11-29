/**
 * Small panels for the student portal: the real sync state and the receipt.
 * Neither panel receives grading data or answer keys.
 */

import { useEffect, useRef } from "react";

import type { Receipt } from "./client";
import { formatServerTime } from "./client";

export type SyncState =
  | "saved"
  | "saving"
  | "offline"
  | "retrying"
  | "needs_access"
  | "closed"
  | "paused";

function queuedLabel(queued: number): string {
  if (queued === 1) return "1 respuesta en cola";
  return `${queued} respuestas en cola`;
}

function syncText(state: SyncState, queued: number): string {
  switch (state) {
    case "saving":
      return "Guardando…";
    case "offline":
      return `Sin conexión · ${queuedLabel(queued)}`;
    case "retrying":
      return "Reintentando…";
    case "needs_access":
      return queued > 0
        ? `Necesitás ingresar tu PIN de nuevo · ${queuedLabel(queued)}`
        : "Necesitás ingresar tu PIN de nuevo";
    case "closed":
      return `Intento cerrado · ${queuedLabel(queued)}`;
    case "paused":
      return `En pausa · ${queuedLabel(queued)}`;
    default:
      return "Guardado";
  }
}

function syncTone(state: SyncState): string {
  switch (state) {
    case "saved":
      return "text-success";
    case "saving":
      return "text-info";
    case "retrying":
    case "offline":
    case "closed":
    case "paused":
      return "text-warning";
    default:
      return "text-error";
  }
}

function SyncIcon({ state }: { state: SyncState }) {
  return (
    <svg
      aria-hidden="true"
      focusable="false"
      viewBox="0 0 20 20"
      width="20"
      height="20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={`shrink-0 ${syncTone(state)}`}
    >
      {state === "saved" ? <path d="M4 10.5 8 14.5 16 6" /> : null}
      {state === "saving" || state === "retrying" ? (
        <>
          <path d="M16 10a6 6 0 1 1-2-4.5" />
          <path d="M16 4v4h-4" />
        </>
      ) : null}
      {state === "offline" ||
      state === "needs_access" ||
      state === "closed" ||
      state === "paused" ? (
        <>
          <path d="M10 3.5 18 16.5H2z" />
          <path d="M10 8.5v3.5" />
          <path d="M10 14.2v.3" />
        </>
      ) : null}
    </svg>
  );
}

function syncHint(state: SyncState): string {
  switch (state) {
    case "saving":
      return "El servidor confirma cada respuesta antes de marcarla como guardada.";
    case "offline":
      return "La cola se envía sola al recuperar la conexión.";
    case "retrying":
      return "Reintentamos en segundo plano; podés seguir respondiendo.";
    case "needs_access":
      return "Tus respuestas siguen en este dispositivo hasta que ingreses el PIN.";
    case "closed":
      return "Las respuestas pendientes quedan guardadas aquí para revisión del docente.";
    case "paused":
      return "El tiempo en pausa no corre. La cola se envía sola al reanudar.";
    default:
      return "Tus respuestas están guardadas en el servidor.";
  }
}

export function SyncIndicator({ state, queued }: { state: SyncState; queued: number }) {
  return (
    <div className="space-y-1">
      <p className="flex items-center gap-2 text-sm font-medium">
        <SyncIcon state={state} />
        <span role="status" aria-live="polite">
          {syncText(state, queued)}
        </span>
      </p>
      <p className="text-sm leading-relaxed">{syncHint(state)}</p>
    </div>
  );
}

export function ReceiptPanel({ receipt }: { receipt: Receipt }) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  const status = receipt.status === "graded" ? "Calificado" : "Entregado";

  useEffect(() => {
    headingRef.current?.focus();
  }, []);

  return (
    <section aria-labelledby="receipt-heading" className="mx-auto max-w-2xl">
      <div className="card border border-base-300 bg-base-100">
        <div className="card-body gap-5">
          <div>
            <p className="badge badge-success">Entrega confirmada</p>
            <h1
              id="receipt-heading"
              ref={headingRef}
              tabIndex={-1}
              className="mt-3 text-3xl font-bold tracking-tight"
            >
              Entrega registrada
            </h1>
          </div>
          <p className="max-w-prose leading-relaxed">
            El servidor confirmó tu entrega. Guardá estos datos como recibo.
          </p>
          <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2 text-sm">
            <dt className="font-semibold">Intento</dt>
            <dd className="break-all font-mono">{receipt.attempt_id}</dd>
            <dt className="font-semibold">Código de la evaluación</dt>
            <dd className="break-all font-mono">{receipt.assignment_code}</dd>
            <dt className="font-semibold">Versión</dt>
            <dd>{receipt.exam_version}</dd>
            <dt className="font-semibold">Estado</dt>
            <dd>{status}</dd>
            <dt className="font-semibold">Hora del servidor</dt>
            <dd>{formatServerTime(receipt.submitted_at)}</dd>
          </dl>
          <div className="alert alert-info alert-soft">
            <p>
              El recibo no incluye la nota ni las respuestas correctas. Tu docente las publicará
              según la configuración de la evaluación.
            </p>
          </div>
          <p className="text-sm leading-relaxed">
            Podés cerrar esta pestaña. Si necesitás otra copia, tomá una captura de esta pantalla.
          </p>
        </div>
      </div>
    </section>
  );
}
