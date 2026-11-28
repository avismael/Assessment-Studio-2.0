import { useState } from "react";
import type { ChangeEvent } from "react";

import { importRoster } from "../api";
import type { Group, ImportResult } from "../api";
import { errorParts, importStatusLabel } from "../demo";
import type { ErrorParts } from "../demo";
import { ApiErrorAlert, GroupPicker, LoadingBlock, PanelNote, StatusNote } from "./shared";
import { useEnrollments } from "./useEnrollments";

const maxBytes = 1024 * 1024;

export function RosterPanel({
  tenantId,
  groups,
  selectedGroupId,
  onSelectGroup,
  canImport,
}: {
  tenantId: string;
  groups: Group[];
  selectedGroupId: string;
  onSelectGroup: (groupId: string) => void;
  canImport: boolean;
}) {
  const [fileName, setFileName] = useState("");
  const [csvText, setCsvText] = useState("");
  const [preview, setPreview] = useState<ImportResult | null>(null);
  const [importError, setImportError] = useState<ErrorParts | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [confirmBusy, setConfirmBusy] = useState(false);
  const { enrollments, loading, error: loadError, reload } = useEnrollments(
    tenantId,
    selectedGroupId,
  );

  async function pickFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    setPreview(null);
    setImportError(null);
    setStatus(null);
    if (!file) {
      setFileName("");
      setCsvText("");
      return;
    }
    if (file.size > maxBytes) {
      setFileName("");
      setCsvText("");
      setImportError({
        code: null,
        message: "El archivo supera 1 MiB. La API rechaza archivos más grandes.",
      });
      return;
    }
    try {
      setCsvText(await file.text());
      setFileName(file.name);
    } catch {
      setFileName("");
      setCsvText("");
      setImportError({ code: null, message: "No se pudo leer el archivo CSV." });
    }
  }

  async function runImport(mode: "preview" | "confirm") {
    if (!selectedGroupId || !csvText) return;
    setImportError(null);
    setStatus(null);
    if (mode === "preview") setPreviewBusy(true);
    else setConfirmBusy(true);
    try {
      const result = await importRoster(tenantId, selectedGroupId, csvText, mode);
      setPreview(result);
      if (mode === "confirm") {
        setStatus(
          `Importación confirmada. Filas procesadas: ${result.summary.rows}; inscritos: ${result.summary.enrolled}.`,
        );
        await reload();
      }
    } catch (caught) {
      setPreview(null);
      setImportError(errorParts(caught));
    } finally {
      setPreviewBusy(false);
      setConfirmBusy(false);
    }
  }

  const previewReady =
    preview?.mode === "preview" && preview.summary.errors === 0 && !previewBusy && !confirmBusy;

  return (
    <section aria-labelledby="roster-title" className="space-y-6">
      <div>
        <h2 id="roster-title" className="text-2xl font-bold tracking-tight">
          Nómina
        </h2>
        <p className="mt-2 max-w-prose text-sm leading-relaxed text-base-content/70">
          Importá estudiantes con un CSV de cabecera{" "}
          <span className="font-mono">nie,first_name,last_name</span>. La previsualización no
          escribe nada; la confirmación es una sola transacción.
        </p>
      </div>

      <GroupPicker groups={groups} value={selectedGroupId} onChange={onSelectGroup} />

      {canImport && groups.length > 0 ? (
        <form
          className="card border border-base-300 bg-base-100"
          onSubmit={(event) => {
            event.preventDefault();
            void runImport("preview");
          }}
        >
          <div className="card-body gap-4">
            <h3 className="card-title text-lg">Importar nómina</h3>
            <fieldset className="fieldset gap-4">
              <legend className="fieldset-legend">Archivo CSV</legend>
              <div>
                <label htmlFor="roster-file" className="label">
                  Archivo CSV
                </label>
                <input
                  id="roster-file"
                  type="file"
                  accept=".csv,text/csv"
                  className="file-input min-h-11 w-full"
                  onChange={(event) => void pickFile(event)}
                />
                <p className="label">
                  Hasta 1000 filas y 1 MiB. El NIE se conserva como texto, incluidos los ceros
                  iniciales.
                </p>
              </div>
              {fileName ? (
                <p className="text-sm">
                  Archivo cargado: <span className="font-mono">{fileName}</span>
                </p>
              ) : null}
              <div className="flex flex-wrap gap-3">
                <button
                  type="submit"
                  className="btn min-h-11 motion-reduce:transition-none"
                  disabled={!csvText || !selectedGroupId || previewBusy || confirmBusy}
                >
                  {previewBusy ? <span className="loading loading-spinner loading-sm" aria-hidden="true" /> : null}
                  Previsualizar
                </button>
                <button
                  type="button"
                  className="btn btn-primary min-h-11 motion-reduce:transition-none"
                  disabled={!previewReady}
                  onClick={() => void runImport("confirm")}
                >
                  {confirmBusy ? <span className="loading loading-spinner loading-sm" aria-hidden="true" /> : null}
                  Confirmar importación
                </button>
              </div>
              {preview?.mode === "preview" && preview.summary.errors > 0 ? (
                <div className="alert alert-warning alert-soft">
                  <p>
                    La previsualización encontró {preview.summary.errors} fila(s) con errores.
                    Corregí el archivo y volvé a previsualizar antes de confirmar.
                  </p>
                </div>
              ) : null}
              {preview?.mode === "preview" && preview.summary.errors === 0 ? (
                <div role="status" className="alert alert-info alert-soft">
                  <p>Previsualización lista. Todavía no se guardó nada.</p>
                </div>
              ) : null}
              {importError ? <ApiErrorAlert error={importError} /> : null}
              {status ? <StatusNote>{status}</StatusNote> : null}
            </fieldset>
          </div>
        </form>
      ) : (
        <PanelNote>
          {canImport
            ? "Creá un grupo antes de importar una nómina."
            : "Tu rol puede consultar la nómina, pero no importar estudiantes ni editar adecuaciones."}
        </PanelNote>
      )}

      {preview ? (
        <div className="card border border-base-300 bg-base-100">
          <div className="card-body gap-4">
            <h3 className="card-title text-lg">
              {preview.mode === "confirm" ? "Resultado de la importación" : "Previsualización"}
            </h3>
            <div className="stats stats-vertical w-full border border-base-300 sm:stats-horizontal">
              <div className="stat">
                <div className="stat-title">Filas</div>
                <div className="stat-value text-2xl">{preview.summary.rows}</div>
              </div>
              <div className="stat">
                <div className="stat-title">Válidas</div>
                <div className="stat-value text-2xl">{preview.summary.valid}</div>
              </div>
              <div className="stat">
                <div className="stat-title">Con errores</div>
                <div className="stat-value text-2xl">{preview.summary.errors}</div>
              </div>
              <div className="stat">
                <div className="stat-title">Nuevos</div>
                <div className="stat-value text-2xl">{preview.summary.new_students}</div>
              </div>
              <div className="stat">
                <div className="stat-title">
                  {preview.mode === "confirm" ? "Inscritos" : "Ya inscritos"}
                </div>
                <div className="stat-value text-2xl">
                  {preview.mode === "confirm"
                    ? preview.summary.enrolled
                    : preview.summary.already_enrolled}
                </div>
              </div>
            </div>
            <div className="overflow-x-auto">
              <table className="table">
                <caption className="sr-only">Filas del archivo CSV</caption>
                <thead>
                  <tr>
                    <th scope="col">Línea</th>
                    <th scope="col">NIE</th>
                    <th scope="col">Nombre</th>
                    <th scope="col">Estado</th>
                    <th scope="col">Errores</th>
                  </tr>
                </thead>
                <tbody>
                  {preview.rows.map((row) => {
                    const statusLabel = importStatusLabel(row.status);
                    return (
                      <tr key={`${row.line}-${row.nie}`}>
                        <td>{row.line}</td>
                        <td className="font-mono text-sm whitespace-nowrap">{row.nie}</td>
                        <td className="whitespace-nowrap">
                          {row.first_name} {row.last_name}
                        </td>
                        <td>
                          <span className={`badge ${statusLabel.badge}`}>{statusLabel.label}</span>
                        </td>
                        <td className="text-sm">{row.errors.length > 0 ? row.errors.join("; ") : "—"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      ) : null}

      <div className="card border border-base-300 bg-base-100">
        <div className="card-body gap-4">
          <h3 className="card-title text-lg">
            Nómina actual
            {enrollments.length > 0 ? (
              <span className="badge badge-neutral">{enrollments.length}</span>
            ) : null}
          </h3>
          {!selectedGroupId ? (
            <div className="alert">
              <p>Elegí un grupo para consultar su nómina.</p>
            </div>
          ) : loading ? (
            <LoadingBlock label="Cargando nómina" />
          ) : loadError ? (
            <ApiErrorAlert error={loadError} onRetry={() => void reload()} />
          ) : (
            <div className="overflow-x-auto">
              <table className="table">
                <caption className="sr-only">Estudiantes inscritos en el grupo</caption>
                <thead>
                  <tr>
                    <th scope="col">NIE</th>
                    <th scope="col">Estudiante</th>
                    <th scope="col">Tiempo extra</th>
                    <th scope="col">Lectura en voz alta</th>
                  </tr>
                </thead>
                <tbody>
                  {enrollments.length === 0 ? (
                    <tr>
                      <td colSpan={4}>No hay estudiantes inscritos en este grupo.</td>
                    </tr>
                  ) : (
                    enrollments.map((enrollment) => (
                      <tr key={enrollment.student_id}>
                        <td className="font-mono text-sm whitespace-nowrap">{enrollment.external_id}</td>
                        <td className="whitespace-nowrap">
                          {enrollment.first_name} {enrollment.last_name}
                        </td>
                        <td>{enrollment.accommodation.extra_time_percent} %</td>
                        <td>{enrollment.accommodation.read_aloud ? "Sí" : "No"}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          )}
          <p className="text-xs text-base-content/60">
            Las adecuaciones se editan en la pestaña Adecuaciones. Acá solo se consultan.
          </p>
        </div>
      </div>
    </section>
  );
}
