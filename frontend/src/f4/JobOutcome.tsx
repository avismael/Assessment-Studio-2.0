/**
 * Job status and failure guidance shared by the generation and rubric panels.
 * The AI is never simulated: a failed job keeps its sanitized error code and
 * the UI points at the manual path instead of inventing a result.
 */

import { Link } from "react-router";

import type { AiJob } from "./client";
import { MAX_POLL_ATTEMPTS, formatDateTime, isTerminal } from "./client";
import { JobStatusBadge, Note } from "./shared";

export interface FailureGuidance {
  title: string;
  message: string;
  manual: boolean;
}

const guidance: Record<string, FailureGuidance> = {
  provider_disabled: {
    title: "El proveedor de IA está deshabilitado",
    message:
      "La generación asistida no está disponible en esta fase. Podés crear el contenido manualmente en el banco de preguntas; no se simula ningún resultado ni se publica nada automáticamente.",
    manual: true,
  },
  timeout: {
    title: "El proveedor no respondió a tiempo",
    message:
      "El trabajo falló por tiempo de espera y no produjo contenido. Reintentá con una solicitud más pequeña o creá el contenido manualmente en el banco.",
    manual: true,
  },
  invalid_output: {
    title: "La salida no cumplió el esquema de preguntas",
    message:
      "El servidor descartó el resultado y no creó candidatos. Ajustá el tema o las instrucciones y reintentá, o creá el ítem manualmente.",
    manual: true,
  },
  invalid_suggestion: {
    title: "La sugerencia excedió el máximo de un criterio",
    message:
      "El servidor la rechazó y no se registró ninguna nota. Revisá la rúbrica y la respuesta, o calificá manualmente en la revisión.",
    manual: false,
  },
  invalid_request: {
    title: "La solicitud no cumple el contrato",
    message: "Revisá los campos obligatorios e intentá de nuevo. Si persiste, reportá el problema.",
    manual: false,
  },
};

export function failureGuidance(code: string | null | undefined): FailureGuidance {
  if (code && guidance[code]) return guidance[code];
  return {
    title: "El trabajo falló",
    message:
      "No se generó contenido. Reintentá la solicitud o creá el contenido manualmente en el banco.",
    manual: true,
  };
}

export function JobFailureAlert({
  code,
  manualLabel = "Ir al banco de preguntas",
}: {
  code: string | null | undefined;
  manualLabel?: string;
}) {
  const guidanceForCode = failureGuidance(code);
  return (
    <div role="alert" className="alert alert-warning alert-soft">
      <div className="min-w-0 space-y-2 text-sm leading-relaxed">
        <p className="text-base font-semibold">{guidanceForCode.title}</p>
        {code ? <p className="font-mono text-xs font-semibold">{code}</p> : null}
        <p>{guidanceForCode.message}</p>
        {guidanceForCode.manual ? (
          <Link to="/app/f2" className="link link-primary font-medium">
            {manualLabel}
          </Link>
        ) : null}
      </div>
    </div>
  );
}

export function JobOutcome({
  job,
  pollAttempt,
  cancelling = false,
  onCancel,
}: {
  job: AiJob | null;
  pollAttempt: number;
  cancelling?: boolean;
  onCancel?: () => void;
}) {
  if (!job) return null;
  const pending = !isTerminal(job.status);
  return (
    <div className="space-y-3 rounded-box border border-base-300 p-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <span className="font-medium">Trabajo de IA</span>
        <JobStatusBadge status={job.status} />
        <span className="text-sm text-base-content/70">
          Intentos: {job.attempts ?? 0}
          {job.latency_ms !== undefined && job.latency_ms !== null
            ? ` · Latencia: ${job.latency_ms} ms`
            : ""}
        </span>
        <span className="text-sm text-base-content/60">
          Creado: {formatDateTime(job.created_at)}
        </span>
      </div>

      {pending ? (
        <p role="status" aria-live="polite" className="text-sm leading-relaxed">
          {pollAttempt === 0
            ? "El trabajo está en cola. Consultando el estado…"
            : `En ${job.status === "running" ? "ejecución" : "cola"} · consulta ${pollAttempt} de ${MAX_POLL_ATTEMPTS}.`}
        </p>
      ) : null}

      {pending && onCancel ? (
        <button
          type="button"
          className="btn btn-outline btn-sm min-h-11 motion-reduce:transition-none"
          onClick={onCancel}
          disabled={cancelling}
        >
          {cancelling ? (
            <span className="loading loading-spinner loading-sm" aria-hidden="true" />
          ) : null}
          Cancelar trabajo
        </button>
      ) : null}

      {job.status === "failed" ? <JobFailureAlert code={job.error_code} /> : null}
      {job.status === "cancelled" ? (
        <Note>El trabajo fue cancelado. No se creó ni se publicó ningún contenido.</Note>
      ) : null}
    </div>
  );
}
