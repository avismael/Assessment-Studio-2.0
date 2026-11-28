import { useId } from "react";
import type { ReactNode } from "react";

import type { Group } from "../api";
import { errorParts, groupLabel } from "../demo";

export function ApiErrorAlert({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const { code, message } = errorParts(error);
  return (
    <div role="alert" className="alert alert-error alert-soft">
      <div className="min-w-0">
        {code ? <p className="font-mono text-xs font-semibold">{code}</p> : null}
        <p className="break-words">{message}</p>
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

export function PanelNote({ children }: { children: ReactNode }) {
  return <div className="alert alert-soft text-sm leading-relaxed">{children}</div>;
}

export function StatusNote({ children }: { children: ReactNode }) {
  return (
    <div role="status" className="alert alert-success alert-soft">
      <p>{children}</p>
    </div>
  );
}

export function GroupPicker({
  groups,
  value,
  onChange,
  disabled = false,
}: {
  groups: Group[];
  value: string;
  onChange: (groupId: string) => void;
  disabled?: boolean;
}) {
  const id = useId();
  return (
    <div className="w-full sm:max-w-md">
      <label htmlFor={id} className="label">
        Grupo
      </label>
      <select
        id={id}
        className="select min-h-11 w-full"
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value)}
      >
        {groups.length === 0 ? <option value="">Todavía no hay grupos</option> : null}
        {groups.map((group) => (
          <option key={group.id} value={group.id}>
            {groupLabel(group)}
          </option>
        ))}
      </select>
    </div>
  );
}
