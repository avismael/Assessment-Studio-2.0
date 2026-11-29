/**
 * Small presentational helpers for the F6 analytics and gradebook workspace.
 * Copy is es-SV; identifiers stay in English.
 */

import type { ReactNode } from "react";

import { describeF6Error, reasonLabel } from "./client";
import type { F6ErrorParts } from "./client";

export function F6Alert({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return <F6AlertParts parts={describeF6Error(error)} onRetry={onRetry} />;
}

export function F6AlertParts({
  parts,
  onRetry,
}: {
  parts: F6ErrorParts;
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
      <p className="break-words">{children}</p>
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

export function Panel({
  id,
  title,
  description,
  children,
}: {
  id: string;
  title: string;
  description?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section aria-labelledby={id} className="card border border-base-300 bg-base-100">
      <div className="card-body gap-4">
        <div>
          <h3 id={id} className="card-title text-lg">
            {title}
          </h3>
          {description ? (
            <p className="mt-1 max-w-prose text-sm leading-relaxed text-base-content/70">
              {description}
            </p>
          ) : null}
        </div>
        {children}
      </div>
    </section>
  );
}

/**
 * Renders a guarded indicator. A `null` value is never replaced by a number:
 * it prints «No calculable» with the machine-readable reason the API sent.
 */
export function IndicatorValue({
  value,
  reason,
  machineOnly = false,
}: {
  value: number | null;
  reason: string | null;
  /** `true` for compact cells: the reason appears without its gloss. */
  machineOnly?: boolean;
}) {
  if (value === null) {
    const gloss = machineOnly ? null : reasonLabel(reason);
    return (
      <span className="inline-flex flex-wrap items-baseline gap-x-1">
        <span className="whitespace-nowrap">No calculable</span>
        {reason ? (
          <span className="font-mono text-xs text-base-content/70">{reason}</span>
        ) : null}
        {gloss ? (
          <span className="whitespace-nowrap text-xs text-base-content/70">({gloss})</span>
        ) : null}
      </span>
    );
  }
  return <span>{value.toFixed(2)}</span>;
}

const statusBadges: Record<string, string> = {
  absent: "badge-neutral",
  pending: "badge-warning",
  confirmed: "badge-success",
};

export function StatusBadge({ status, label }: { status: string; label: string }) {
  return (
    <span className={`badge whitespace-nowrap ${statusBadges[status] ?? "badge-ghost"}`}>
      {label}
    </span>
  );
}
