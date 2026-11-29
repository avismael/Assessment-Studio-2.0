/**
 * Print panel: opens the print-ready HTML for a variant and manages answer
 * sheets.
 *
 * PDF is produced by the browser print dialog; a Word export is out of F5
 * because no safe library exists and a fake `.docx` would be worse than no
 * export. Sheet codes are shown for copying but never stored in the browser.
 *
 * A printed sheet can be assigned to an enrolled student from its row. The
 * server refuses the change once paper entries exist (`409
 * sheet_already_entered`), and a sheet without a student cannot be digitized.
 * `admin` and `director` read this panel but all mutation controls are disabled.
 */

import { useEffect, useId, useState } from "react";

import type { Enrollment } from "../api";
import type { Assignment } from "../f2/teacher/client";
import { assignSheet, createSheet, generateSheets, listSheets, printUrl } from "./client";
import type { PaperSheet, Variant } from "./client";
import {
  AttemptStatusBadge,
  EmptyState,
  F5Alert,
  FormCard,
  LoadingBlock,
  Note,
  SectionHeading,
  StatusLine,
} from "./shared";

function variantLabel(variant: Variant | undefined): string {
  return variant ? `Versión ${variant.label}` : "Versión sin etiqueta";
}

function studentLabel(enrollment: Enrollment): string {
  return `${enrollment.first_name} ${enrollment.last_name} · ${enrollment.external_id}`;
}

function SheetRow({
  sheet,
  tenantId,
  canWrite,
  enrollments,
  onAssigned,
}: {
  sheet: PaperSheet;
  tenantId: string;
  canWrite: boolean;
  enrollments: Enrollment[];
  onAssigned: (sheetCode: string) => Promise<void>;
}) {
  const selectId = useId();
  const [selected, setSelected] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const assigned = sheet.student_id !== null;
  const name =
    sheet.student_name ??
    (sheet.student_id
      ? `${sheet.student_id}${sheet.external_id ? ` · ${sheet.external_id}` : ""}`
      : null);

  async function handleAssign() {
    if (!selected) return;
    setBusy(true);
    setError(null);
    try {
      await assignSheet(tenantId, sheet.id, selected);
      await onAssigned(sheet.code);
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <tr>
      <td>
        <code className="select-all font-mono font-semibold">{sheet.code}</code>
      </td>
      <td>{sheet.variant_label}</td>
      <td className="min-w-56">
        {assigned ? (
          <span>{name ?? "Estudiante asignado"}</span>
        ) : (
          <div className="space-y-2">
            <p className="text-sm font-semibold">Sin estudiante asociado</p>
            <div className="flex flex-wrap items-end gap-2">
              <div className="min-w-48 flex-1">
                <label className="sr-only" htmlFor={selectId}>
                  Estudiante para la hoja {sheet.code}
                </label>
                <select
                  id={selectId}
                  className="select select-sm w-full"
                  value={selected}
                  disabled={!canWrite || busy || enrollments.length === 0}
                  onChange={(event) => setSelected(event.target.value)}
                >
                  <option value="">
                    {enrollments.length === 0
                      ? "No hay estudiantes inscritos"
                      : "Elegí un estudiante"}
                  </option>
                  {enrollments.map((enrollment) => (
                    <option key={enrollment.student_id} value={enrollment.student_id}>
                      {studentLabel(enrollment)}
                    </option>
                  ))}
                </select>
              </div>
              <button
                type="button"
                className="btn btn-sm min-h-11 motion-reduce:transition-none"
                aria-label={`Asignar estudiante a la hoja ${sheet.code}`}
                disabled={!canWrite || busy || !selected}
                onClick={() => void handleAssign()}
              >
                {busy ? "Asignando…" : "Asignar"}
              </button>
            </div>
            {!canWrite ? (
              <p className="text-sm leading-relaxed">
                Solo docencia puede asignar. Tu rol es de solo lectura.
              </p>
            ) : (
              <p className="text-sm leading-relaxed text-base-content/70">
                Esta hoja no se puede digitar hasta que asignes un estudiante.
              </p>
            )}
            {error ? <F5Alert error={error} /> : null}
          </div>
        )}
      </td>
      <td>
        <AttemptStatusBadge status={sheet.attempt_status} />
      </td>
    </tr>
  );
}

export function PrintPanel({
  tenantId,
  assignment,
  canWrite,
  variants,
  enrollments,
}: {
  tenantId: string;
  assignment: Assignment | null;
  canWrite: boolean;
  variants: Variant[];
  enrollments: Enrollment[];
}) {
  const variantSelectId = useId();
  const studentSelectId = useId();
  const [variantId, setVariantId] = useState("");
  const [studentId, setStudentId] = useState("");
  const [sheets, setSheets] = useState<PaperSheet[]>([]);
  const [loadedKey, setLoadedKey] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [copyStatus, setCopyStatus] = useState<string | null>(null);

  const sheetKey = assignment ? `${assignment.id}:${attempt}` : "";
  const loading = assignment !== null && loadedKey !== sheetKey;
  const failed = assignment !== null && loadedKey === sheetKey && error !== null;

  const effectiveVariantId = variants.some((variant) => variant.id === variantId)
    ? variantId
    : (variants[0]?.id ?? "");
  const sheetsForVariant = sheets.filter(
    (sheet) => sheet.variant_id === effectiveVariantId,
  );
  const canPrint = Boolean(effectiveVariantId) && sheetsForVariant.length > 0;

  useEffect(() => {
    if (!assignment) return;
    let active = true;
    listSheets(tenantId, assignment.id).then(
      (next) => {
        if (!active) return;
        setSheets(next);
        setError(null);
        setLoadedKey(sheetKey);
      },
      (caught: unknown) => {
        if (!active) return;
        setError(caught);
        setLoadedKey(sheetKey);
      },
    );
    return () => {
      active = false;
    };
  }, [tenantId, sheetKey, assignment]);

  function openPrintDocument() {
    if (!assignment || !effectiveVariantId || !canPrint) return;
    const url = printUrl(tenantId, assignment.id, effectiveVariantId);
    window.open(url, "_blank", "noopener,noreferrer");
    setStatus("Se solicitó abrir el documento de impresión en una pestaña nueva.");
  }

  async function refreshSheets(): Promise<void> {
    if (!assignment) return;
    const next = await listSheets(tenantId, assignment.id);
    setSheets(next);
    setError(null);
  }

  async function handleAssigned(sheetCode: string): Promise<void> {
    await refreshSheets();
    setStatus(`Se asignó el estudiante a la hoja ${sheetCode}.`);
  }

  async function handleCreateSheet() {
    if (!assignment || !effectiveVariantId) return;
    setBusy(true);
    setError(null);
    setStatus(null);
    try {
      await createSheet(tenantId, assignment.id, {
        variant_id: effectiveVariantId,
        ...(studentId ? { student_id: studentId } : {}),
      });
      await refreshSheets();
      setStatus(
        studentId
          ? "Se creó la hoja para el estudiante elegido."
          : "Se creó una hoja sin estudiante asociado; el código identifica la hoja.",
      );
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  async function handleGenerateSheets() {
    if (!assignment || !effectiveVariantId) return;
    setBusy(true);
    setError(null);
    setStatus(null);
    try {
      const created = await generateSheets(tenantId, assignment.id, effectiveVariantId);
      await refreshSheets();
      setStatus(
        created.length === 1
          ? "Se generó 1 hoja para el grupo."
          : `Se generaron ${created.length} hojas para el grupo.`,
      );
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  async function copyCodes() {
    const text = sheets.map((sheet) => sheet.code).join("\n");
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopyStatus("Códigos copiados al portapapeles.");
    } catch {
      setCopyStatus("No se pudo copiar automáticamente. Seleccioná los códigos de la tabla.");
    }
  }

  if (!assignment) {
    return (
      <EmptyState>
        Elegí una asignación publicada en la barra superior para imprimir y crear hojas.
      </EmptyState>
    );
  }

  return (
    <div className="space-y-6">
      <SectionHeading id="f5-print-heading" title="Impresión y hojas de respuesta">
        El documento se abre listo para imprimir. Elegí «Guardar como PDF» en el diálogo de
        impresión del navegador. La exportación a Word queda fuera de esta fase: no hay una
        librería segura disponible y un archivo <code>.docx</code> falso sería peor que no
        exportar.
      </SectionHeading>

      <FormCard title="Documento de impresión">
        {variants.length === 0 ? (
          <Note tone="warning">
            Esta asignación todavía no tiene versiones. Creá A y B en la pestaña Versiones antes de
            imprimir.
          </Note>
        ) : (
          <div className="space-y-2">
            <label className="label" htmlFor={variantSelectId}>
              Versión a imprimir
            </label>
            <select
              id={variantSelectId}
              className="select w-full sm:max-w-sm"
              value={effectiveVariantId}
              onChange={(event) => setVariantId(event.target.value)}
            >
              {variants.map((variant) => (
                <option key={variant.id} value={variant.id}>
                  {variantLabel(variant)}
                </option>
              ))}
            </select>
            {!loading && !failed && !canPrint ? (
              <p className="text-sm leading-relaxed text-base-content/70">
                Creá al menos una hoja para esta versión. El documento incluye una hoja de
                respuestas por código.
              </p>
            ) : null}
          </div>
        )}

        <div className="card-actions">
          <button
            type="button"
            className="btn btn-primary min-h-11 motion-reduce:transition-none"
            disabled={!canPrint}
            onClick={openPrintDocument}
          >
            Abrir documento de impresión
          </button>
        </div>
        {status ? <StatusLine>{status}</StatusLine> : null}
      </FormCard>

      <FormCard title="Crear hojas">
        <div className="space-y-2">
          <label className="label" htmlFor={studentSelectId}>
            Estudiante (opcional)
          </label>
          <select
            id={studentSelectId}
            className="select w-full sm:max-w-md"
            value={studentId}
            disabled={!canWrite || busy}
            onChange={(event) => setStudentId(event.target.value)}
          >
            <option value="">Sin estudiante asociado</option>
            {enrollments.map((enrollment) => (
              <option key={enrollment.student_id} value={enrollment.student_id}>
                {studentLabel(enrollment)}
              </option>
            ))}
          </select>
          <p className="label">
            La hoja impresa no lleva datos personales: el código identifica la hoja y el estudiante
            se asocia en el sistema.
          </p>
        </div>

        {!canWrite ? (
          <Note>
            Tu rol es de solo lectura: podés imprimir y consultar hojas, pero no crear ni asignar.
          </Note>
        ) : null}

        <div className="flex flex-wrap gap-3">
          <button
            type="button"
            className="btn min-h-11 motion-reduce:transition-none"
            disabled={!canWrite || busy || !effectiveVariantId}
            onClick={() => void handleCreateSheet()}
          >
            Crear hoja
          </button>
          <button
            type="button"
            className="btn btn-outline min-h-11 motion-reduce:transition-none"
            disabled={!canWrite || busy || !effectiveVariantId}
            onClick={() => void handleGenerateSheets()}
          >
            Generar hojas del grupo
          </button>
        </div>

        {error ? <F5Alert error={error} /> : null}
        {busy ? <LoadingBlock label="Guardando hojas" /> : null}
      </FormCard>

      <section aria-labelledby="f5-sheets-heading" className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 id="f5-sheets-heading" className="text-xl font-bold tracking-tight">
            Hojas de la asignación
          </h3>
          <button
            type="button"
            className="btn btn-sm min-h-11 motion-reduce:transition-none"
            disabled={sheets.length === 0}
            onClick={() => void copyCodes()}
          >
            Copiar códigos
          </button>
        </div>
        <p className="text-sm leading-relaxed text-base-content/70">
          Los códigos se pueden copiar para distribuirlos. No contienen datos personales ni
          credenciales: la digitación exige una sesión de personal autenticada. Una hoja sin
          estudiante no se puede digitar hasta que la asignes; la asignación se rechaza si la hoja
          ya tiene entradas.
        </p>
        {copyStatus ? (
          <p role="status" aria-live="polite" className="text-sm">
            {copyStatus}
          </p>
        ) : null}

        {loading ? <LoadingBlock label="Cargando hojas" /> : null}
        {failed ? (
          <F5Alert error={error} onRetry={() => setAttempt((current) => current + 1)} />
        ) : null}
        {!loading && !failed && sheets.length === 0 ? (
          <EmptyState>Esta asignación todavía no tiene hojas.</EmptyState>
        ) : null}

        {!loading && !failed && sheets.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="table table-zebra">
              <caption className="sr-only">Hojas de respuesta de la asignación</caption>
              <thead>
                <tr>
                  <th scope="col">Código</th>
                  <th scope="col">Versión</th>
                  <th scope="col">Estudiante</th>
                  <th scope="col">Estado del intento</th>
                </tr>
              </thead>
              <tbody>
                {sheets.map((sheet) => (
                  <SheetRow
                    key={sheet.code}
                    sheet={sheet}
                    tenantId={tenantId}
                    canWrite={canWrite}
                    enrollments={enrollments}
                    onAssigned={handleAssigned}
                  />
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </section>
    </div>
  );
}
