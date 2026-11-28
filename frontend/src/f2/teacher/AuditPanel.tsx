/**
 * Auditoría: read-only recent events for admin/director roles. Teachers get an
 * explanatory empty state and the panel never issues a request.
 */

import { useCallback, useEffect, useState } from "react";

import { canReadAudit, formatDateTime, listAudit } from "./client";
import type { AuditEvent } from "./client";
import {
  EmptyState,
  ErrorAlert,
  LoadingBlock,
  NoteAlert,
  SectionHeading,
  StatusLine,
} from "./shared";

const actionLabels: Record<string, string> = {
  "attempt.grade": "Calificación de intento",
  "answer.grade": "Revisión de respuesta",
};

export function AuditPanel({ tenantId, roles }: { tenantId: string; roles: string[] }) {
  const allowed = canReadAudit(roles);
  const [events, setEvents] = useState<AuditEvent[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    if (!allowed) return;
    let active = true;
    listAudit(tenantId).then(
      (next) => {
        if (!active) return;
        setEvents(next);
        setError(null);
      },
      (caught: unknown) => {
        if (active) setError(caught);
      },
    );
    return () => {
      active = false;
    };
  }, [tenantId, allowed, revision]);

  const reload = useCallback(() => {
    setRevision((current) => current + 1);
  }, []);

  if (!allowed) {
    return (
      <section aria-labelledby="audit-title" className="space-y-6">
        <SectionHeading id="audit-title" title="Auditoría">
          Registro de eventos de cambios sensibles, en solo lectura.
        </SectionHeading>
        <NoteAlert>
          La auditoría está reservada a administración y dirección. La interfaz no permite editar ni
          borrar eventos, y esta pantalla no realiza ninguna consulta con tu rol actual.
        </NoteAlert>
        <EmptyState>
          No hay eventos visibles para tu rol. Si necesitás una auditoría, pedila a administración o
          dirección de la institución.
        </EmptyState>
      </section>
    );
  }

  const loading = events === null && error === null;

  return (
    <section aria-labelledby="audit-title" className="space-y-6">
      <SectionHeading id="audit-title" title="Auditoría">
        Eventos recientes de cambios sensibles. El registro es append-only: la interfaz solo lee y
        nunca modifica ni borra eventos.
      </SectionHeading>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-base-content/70">
          Últimos 50 eventos de la institución. Los metadatos están saneados y no incluyen claves,
          respuestas ni identificadores personales.
        </p>
        <button
          type="button"
          className="btn min-h-11 motion-reduce:transition-none"
          onClick={reload}
        >
          Actualizar
        </button>
      </div>

      {loading ? <LoadingBlock label="Cargando auditoría" /> : null}
      {error ? <ErrorAlert error={error} onRetry={reload} /> : null}
      {events && events.length === 0 ? (
        <EmptyState>Todavía no hay eventos de auditoría en esta institución.</EmptyState>
      ) : null}

      {events && events.length > 0 ? (
        <div className="card border border-base-300 bg-base-100">
          <div className="card-body gap-4">
            <div className="overflow-x-auto">
              <table className="table">
                <caption className="sr-only">Eventos de auditoría recientes, solo lectura</caption>
                <thead>
                  <tr>
                    <th scope="col">Fecha</th>
                    <th scope="col">Acción</th>
                    <th scope="col">Objetivo</th>
                    <th scope="col">Resultado</th>
                    <th scope="col">Actor</th>
                    <th scope="col">Correlación</th>
                    <th scope="col">Metadatos</th>
                  </tr>
                </thead>
                <tbody>
                  {events.map((event) => (
                    <tr key={event.id}>
                      <td>{formatDateTime(event.created_at)}</td>
                      <td>
                        <span className="block">{actionLabels[event.action] ?? event.action}</span>
                        <span className="block font-mono text-xs text-base-content/60">
                          {event.action}
                        </span>
                      </td>
                      <td>
                        <span className="block">{event.target_type}</span>
                        <span className="block font-mono text-xs text-base-content/60">
                          {event.target_id ?? "—"}
                        </span>
                      </td>
                      <td>{event.result}</td>
                      <td className="font-mono text-xs">{event.actor_user_id ?? "—"}</td>
                      <td className="font-mono text-xs">{event.correlation_id.slice(0, 8)}…</td>
                      <td>
                        <details>
                          <summary className="min-h-11 cursor-pointer">Ver metadatos</summary>
                          <pre className="mt-2 max-w-xs overflow-auto rounded-box bg-base-200 p-2 text-xs">
                            <code>{JSON.stringify(event.metadata, null, 2)}</code>
                          </pre>
                        </details>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      ) : null}

      {events && events.length > 0 ? (
        <StatusLine>
          Mostrando {events.length} evento(s) de solo lectura. Esta pantalla no ofrece acciones de
          edición ni de borrado.
        </StatusLine>
      ) : null}

      <NoteAlert>
        La auditoría registra comandos sensibles ejecutados con éxito. Los intentos rechazados no
        dejan evento en esta fase.
      </NoteAlert>
    </section>
  );
}
