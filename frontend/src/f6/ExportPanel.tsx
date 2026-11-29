/**
 * F6 CSV export. The download uses the authenticated cookie session, so no
 * public link exists; the server filters by tenant, group and period, and the
 * text cells carry formula protection so a spreadsheet does not execute them.
 */

import { useState } from "react";

import type { Group } from "../api";
import { groupLabel } from "../demo";
import type { Assignment } from "../f2/teacher/client";
import { exportGradebookCsv } from "./client";
import { F6Alert, Note, Panel, StatusLine } from "./shared";

interface ExportPanelProps {
  tenantId: string;
  assignment: Assignment;
  groups: Group[];
  /** Only changes the copy: the server keeps the tenant scope for every role. */
  canWrite: boolean;
}

export function ExportPanel({ tenantId, assignment, groups, canWrite }: ExportPanelProps) {
  const [period, setPeriod] = useState("");
  const [group, setGroup] = useState(assignment.group_id);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [failure, setFailure] = useState<unknown>(null);

  const ready = period.trim() !== "" && !busy;

  async function download() {
    if (!ready) return;
    setBusy(true);
    setStatus(null);
    setFailure(null);
    try {
      const file = await exportGradebookCsv(tenantId, { period: period.trim(), group });
      const url = URL.createObjectURL(file.blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = file.filename;
      document.body.append(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setStatus(`Descarga iniciada: ${file.filename}.`);
    } catch (caught) {
      setFailure(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 id="f6-export-title" className="text-2xl font-bold tracking-tight">
          Exportación del libro
        </h2>
        <p className="mt-2 max-w-prose text-sm leading-relaxed text-base-content/70">
          El archivo se descarga con la sesión autenticada de personal: no se genera un enlace
          público ni se copia a otro origen. El servidor filtra por institución, grupo y período, y
          la exportación no amplía el alcance que ya tenés.
        </p>
      </div>

      <Panel
        id="f6-export-file"
        title="Descargar el libro en CSV"
        description="Cada celda de texto sale con protección de fórmulas: una hoja de cálculo no ejecuta el contenido aunque empiece con =, +, - o @."
      >
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-1">
            <label className="label" htmlFor="f6-export-period">
              Período a exportar
            </label>
            <input
              id="f6-export-period"
              className="input w-full"
              placeholder="2026-1"
              value={period}
              onChange={(event) => setPeriod(event.target.value)}
            />
          </div>
          <div className="space-y-1">
            <label className="label" htmlFor="f6-export-group">
              Grupo a exportar
            </label>
            <select
              id="f6-export-group"
              className="select w-full"
              value={group}
              onChange={(event) => setGroup(event.target.value)}
            >
              <option value="">Todos los grupos del alcance</option>
              {groups.map((entry) => (
                <option key={entry.id} value={entry.id}>
                  {groupLabel(entry)}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            className="btn btn-primary min-h-11 motion-reduce:transition-none"
            disabled={!ready}
            onClick={() => void download()}
          >
            Descargar CSV
          </button>
          {period.trim() === "" ? (
            <span className="text-sm text-base-content/70">
              Elegí el período para acotar la exportación.
            </span>
          ) : null}
        </div>

        {failure ? <F6Alert error={failure} /> : null}
        {status ? <StatusLine>{status}</StatusLine> : null}

        <Note>
          La exportación incluye estado, puntos y máximo por entrada, con pendientes y ausentes
          marcados aparte. No convierte una ausencia en cero ni recalcula la nota en el navegador.
          {canWrite
            ? ""
            : " Tu rol puede exportar, pero no modificar el libro."}
        </Note>
      </Panel>
    </div>
  );
}
