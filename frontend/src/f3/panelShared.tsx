/**
 * Small presentational helpers for the F3 live panel.
 * Copy is es-SV; identifiers stay in English.
 */

import type { ReactNode } from "react";

import { describeLiveError } from "./liveClient";
import type { ConnectionState, LiveIncident } from "./liveClient";
import { connectionLabel, eventLabel, severityLabel } from "./liveClient";

export function LiveAlert({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const parts = describeLiveError(error);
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

export function Note({ tone = "info", children }: { tone?: "info" | "warning" | "success"; children: ReactNode }) {
  const toneClass =
    tone === "warning" ? "alert-warning" : tone === "success" ? "alert-success" : "alert-info";
  return (
    <div className={`alert ${toneClass} alert-soft`}>
      <div className="min-w-0 text-sm leading-relaxed">{children}</div>
    </div>
  );
}

const connectionBadgeClass: Record<ConnectionState, string> = {
  connected: "badge-success",
  stale: "badge-warning",
  offline: "badge-error",
};

/** Connection is technical state, so the label always accompanies the color. */
export function ConnectionBadge({ state }: { state: ConnectionState }) {
  const tone = connectionBadgeClass[state] ?? "badge-ghost";
  return (
    <span className={`badge badge-sm whitespace-nowrap ${tone}`}>
      {connectionLabel(state)}
    </span>
  );
}

function incidentTone(severity: string): string {
  if (severity === "critical" || severity === "high") return "badge-error";
  if (severity === "warning" || severity === "medium") return "badge-warning";
  return "badge-ghost";
}

export function IncidentChips({ incidents }: { incidents: LiveIncident[] }) {
  if (incidents.length === 0) {
    return <span className="text-base-content/60">—</span>;
  }
  return (
    <ul className="flex flex-wrap gap-1">
      {incidents.map((incident) => (
        <li key={incident.kind}>
          <span
            className={`badge badge-sm whitespace-nowrap ${incidentTone(incident.severity)}`}
          >
            {`${eventLabel(incident.kind)} ×${incident.occurrences}`}
            <span className="sr-only"> ({severityLabel(incident.severity)})</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

export function EmptyState({ children }: { children: ReactNode }) {
  return (
    <div className="alert">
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
