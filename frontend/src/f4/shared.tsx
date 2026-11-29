/**
 * Small presentational helpers for the F4 AI workspace.
 * Copy is es-SV; identifiers stay in English.
 */

import type { ReactNode } from "react";

import { describeAiError } from "./client";
import type { AiErrorParts } from "./client";

export function AiAlert({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const parts: AiErrorParts = describeAiError(error);
  return <AiAlertParts parts={parts} onRetry={onRetry} />;
}

export function AiAlertParts({
  parts,
  onRetry,
}: {
  parts: AiErrorParts;
  onRetry?: () => void;
}) {
  return (
    <div role="alert" className="alert alert-error alert-soft">
      <div className="min-w-0">
        {parts.code ? <p className="font-mono text-xs font-semibold">{parts.code}</p> : null}
        <p className="break-words">{parts.message}</p>
      </div>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="btn btn-sm min-h-11 motion-reduce:transition-none"
        >
          Reintentar
        </button>
      ) : null}
    </div>
  );
}

export function Note({
  tone = "info",
  children,
}: {
  tone?: "info" | "warning" | "success";
  children: ReactNode;
}) {
  const toneClass =
    tone === "warning" ? "alert-warning" : tone === "success" ? "alert-success" : "alert-info";
  return (
    <div className={`alert ${toneClass} alert-soft`}>
      <div className="min-w-0 text-sm leading-relaxed">{children}</div>
    </div>
  );
}

export function StatusLine({ children }: { children: ReactNode }) {
  return (
    <div role="status" aria-live="polite" className="alert alert-success alert-soft">
      <p>{children}</p>
    </div>
  );
}

export function LoadingBlock({ label }: { label: string }) {
  return (
    <div aria-busy="true" aria-live="polite" className="space-y-3">
      <span className="sr-only">{label}</span>
      <div className="skeleton h-4 w-2/3" />
      <div className="skeleton h-4 w-1/2" />
      <div className="skeleton h-4 w-3/4" />
    </div>
  );
}

export function EmptyState({ children }: { children: ReactNode }) {
  return (
    <div className="alert">
      <p>{children}</p>
    </div>
  );
}

export function SectionHeading({
  id,
  title,
  children,
}: {
  id: string;
  title: string;
  children?: ReactNode;
}) {
  return (
    <div>
      <h2 id={id} className="text-2xl font-bold tracking-tight">
        {title}
      </h2>
      {children ? (
        <p className="mt-2 max-w-prose text-sm leading-relaxed text-base-content/70">{children}</p>
      ) : null}
    </div>
  );
}

export function FormCard({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="card border border-base-300 bg-base-100">
      <div className="card-body gap-4 border-t-4 border-primary">
        <h3 className="card-title text-lg">{title}</h3>
        {children}
      </div>
    </section>
  );
}

const jobStatusLabels: Record<string, string> = {
  queued: "En cola",
  running: "En ejecución",
  succeeded: "Completado",
  failed: "Falló",
  cancelled: "Cancelado",
};

const jobStatusBadges: Record<string, string> = {
  queued: "badge-neutral",
  running: "badge-info",
  succeeded: "badge-success",
  failed: "badge-error",
  cancelled: "badge-warning",
};

export function jobStatusLabel(status: string): string {
  return jobStatusLabels[status] ?? "Estado desconocido";
}

export function jobStatusBadge(status: string): string {
  return jobStatusBadges[status] ?? "badge-ghost";
}

export function JobStatusBadge({ status }: { status: string }) {
  return (
    <span className={`badge whitespace-nowrap ${jobStatusBadge(status)}`}>
      {jobStatusLabel(status)}
    </span>
  );
}

const libraryStatusLabels: Record<string, string> = {
  draft: "Borrador",
  in_review: "En revisión",
  approved: "Aprobado",
  rejected: "Rechazado",
};

const libraryStatusBadges: Record<string, string> = {
  draft: "badge-neutral",
  in_review: "badge-info",
  approved: "badge-success",
  rejected: "badge-error",
};

export function libraryStatusLabel(status: string): string {
  return libraryStatusLabels[status] ?? "Estado desconocido";
}

export function LibraryStatusBadge({ status }: { status: string }) {
  return (
    <span className={`badge whitespace-nowrap ${libraryStatusBadges[status] ?? "badge-ghost"}`}>
      {libraryStatusLabel(status)}
    </span>
  );
}

export function uncertaintyLabel(value: string | number | boolean | null | undefined): string {
  if (value === null || value === undefined) return "No informada";
  if (typeof value === "boolean") return value ? "Incierta" : "Sin incertidumbre";
  if (typeof value === "number") return `Nivel ${value}`;
  const normalized = value.trim().toLowerCase();
  if (normalized === "low") return "Baja";
  if (normalized === "medium" || normalized === "mid") return "Media";
  if (normalized === "high") return "Alta";
  return value;
}
