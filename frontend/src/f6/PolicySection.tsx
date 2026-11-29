/**
 * F6 gradebook policies: versioned periods whose weights must sum 100.
 *
 * Publishing freezes a policy: the editor only offers a new version afterwards.
 * Only drafts can be edited (the API rejects `PATCH` on published policies with
 * `409 policy_published`).
 */

import { useState } from "react";

import {
  RECOVERY_PRECEDENCES,
  RECOVERY_PRECEDENCE_LABELS,
  createPolicy,
  policyStateLabel,
  publishPolicy,
  updatePolicy,
} from "./client";
import type {
  GradebookPolicy,
  PolicyInput,
  PolicyWeight,
  RecoveryPrecedence,
} from "./client";
import { EmptyState, F6Alert, LoadingBlock, Note, Panel, StatusLine } from "./shared";

interface WeightRow {
  category: string;
  weight: string;
}

interface EditorState {
  mode: "create" | "edit";
  id: string | null;
  period_label: string;
  weights: WeightRow[];
  absent_as_zero: boolean;
  recovery_precedence: string;
}

function blankEditor(): EditorState {
  return {
    mode: "create",
    id: null,
    period_label: "",
    weights: [{ category: "", weight: "" }],
    absent_as_zero: false,
    recovery_precedence: "original",
  };
}

function editorFrom(policy: GradebookPolicy, mode: "create" | "edit"): EditorState {
  return {
    mode,
    id: mode === "edit" ? policy.id : null,
    period_label: policy.period_label,
    weights:
      policy.weights.length === 0
        ? [{ category: "", weight: "" }]
        : policy.weights.map((weight) => ({
            category: weight.category,
            weight: String(weight.weight),
          })),
    absent_as_zero: policy.absent_as_zero,
    recovery_precedence: policy.recovery_precedence,
  };
}

function parseWeights(rows: WeightRow[]): PolicyWeight[] {
  return rows.map((row) => ({
    category: row.category.trim(),
    weight: Number(row.weight.trim() === "" ? 0 : row.weight),
  }));
}

function weightsSum(parsed: PolicyWeight[]): number {
  return Math.round(parsed.reduce((total, entry) => total + entry.weight, 0) * 10) / 10;
}

function weightsText(weights: PolicyWeight[]): string {
  return weights.map((weight) => `${weight.category} ${weight.weight} %`).join(" · ");
}

interface PolicySectionProps {
  tenantId: string;
  /** Policies belong to `admin`; publishing freezes the version. */
  canAuthor: boolean;
  policies: GradebookPolicy[];
  loading: boolean;
  error: unknown;
  onReload: () => void;
  onSaved: (policy: GradebookPolicy) => void;
}

export function PolicySection({
  tenantId,
  canAuthor,
  policies,
  loading,
  error,
  onReload,
  onSaved,
}: PolicySectionProps) {
  const [editor, setEditor] = useState<EditorState | null>(null);
  const [publishTarget, setPublishTarget] = useState<GradebookPolicy | null>(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [failure, setFailure] = useState<unknown>(null);

  const parsed = editor ? parseWeights(editor.weights) : [];
  const sum = weightsSum(parsed);
  const filled = editor
    ? editor.weights.some((row) => row.category.trim() !== "" || row.weight.trim() !== "")
    : false;
  const categories = parsed.map((entry) => entry.category);
  const uniqueCategories =
    categories.every((category) => category !== "") &&
    new Set(categories.map((category) => category.toLocaleLowerCase("es-SV"))).size ===
      categories.length;
  const sumOk = parsed.length > 0 && uniqueCategories && Math.abs(sum - 100) < 0.001;
  const canSave =
    canAuthor &&
    editor !== null &&
    editor.period_label.trim() !== "" &&
    parsed.length > 0 &&
    sumOk &&
    !busy;

  function openCreate(policy?: GradebookPolicy) {
    setEditor(policy ? editorFrom(policy, "create") : blankEditor());
    setStatus(null);
    setFailure(null);
    setPublishTarget(null);
  }

  function updateRow(index: number, patch: Partial<WeightRow>) {
    setEditor((current) => {
      if (!current) return current;
      return {
        ...current,
        weights: current.weights.map((row, position) =>
          position === index ? { ...row, ...patch } : row,
        ),
      };
    });
  }

  async function save() {
    if (!editor || !canSave) return;
    setBusy(true);
    setStatus(null);
    setFailure(null);
    const input: PolicyInput = {
      period_label: editor.period_label.trim(),
      weights: parsed,
      absent_as_zero: editor.absent_as_zero,
      recovery_precedence: editor.recovery_precedence,
    };
    try {
      const saved =
        editor.mode === "edit" && editor.id
          ? await updatePolicy(tenantId, editor.id, input)
          : await createPolicy(tenantId, input);
      onSaved(saved);
      setStatus(
        editor.mode === "edit"
          ? `Borrador actualizado: versión ${saved.version} del período ${saved.period_label}.`
          : `Borrador guardado: versión ${saved.version} del período ${saved.period_label}.`,
      );
      setEditor(null);
    } catch (caught) {
      setFailure(caught);
    } finally {
      setBusy(false);
    }
  }

  async function publish() {
    if (!publishTarget || !canAuthor) return;
    setBusy(true);
    setStatus(null);
    setFailure(null);
    try {
      const published = await publishPolicy(tenantId, publishTarget.id);
      onSaved(published);
      setStatus(
        `Versión ${published.version} publicada. Queda congelada; cualquier cambio exige una versión nueva.`,
      );
      setPublishTarget(null);
    } catch (caught) {
      setFailure(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel
      id="f6-policies-title"
      title="Políticas del libro"
      description="Cada política pertenece a un período y tiene versión. Los pesos deben sumar 100 % dentro de la política; publicar la congela."
    >
      {failure ? <F6Alert error={failure} /> : null}
      {status ? <StatusLine>{status}</StatusLine> : null}
      {error ? <F6Alert error={error} onRetry={onReload} /> : null}
      {loading ? <LoadingBlock label="Cargando políticas" /> : null}

      {!loading && !error && policies.length === 0 ? (
        <EmptyState>
          Todavía no hay políticas en esta institución. Creá un borrador para definir las
          ponderaciones del período.
        </EmptyState>
      ) : null}

      {policies.length > 0 ? (
        <div className="overflow-x-auto">
          <table className="table table-sm">
            <caption className="sr-only">Políticas del libro por período, versión y estado.</caption>
            <thead>
              <tr>
                <th scope="col">Período</th>
                <th scope="col">Versión</th>
                <th scope="col">Estado</th>
                <th scope="col">Pesos</th>
                <th scope="col">Acciones</th>
              </tr>
            </thead>
            <tbody>
              {policies.map((policy) => (
                <tr key={policy.id}>
                  <th scope="row" className="whitespace-nowrap">
                    {policy.period_label}
                  </th>
                  <td className="whitespace-nowrap">Versión {policy.version}</td>
                  <td>
                    <span
                      className={`badge whitespace-nowrap ${
                        policy.state === "published" ? "badge-success" : "badge-outline"
                      }`}
                    >
                      {policyStateLabel(policy.state)}
                    </span>
                  </td>
                  <td className="min-w-48 text-sm">{weightsText(policy.weights)}</td>
                  <td>
                    {canAuthor ? (
                      <span className="flex flex-wrap gap-2">
                        {policy.state === "draft" ? (
                          <>
                            <button
                              type="button"
                              className="btn btn-sm min-h-11 motion-reduce:transition-none"
                              onClick={() => {
                                setPublishTarget(null);
                                setEditor(editorFrom(policy, "edit"));
                                setStatus(null);
                                setFailure(null);
                              }}
                            >
                              Editar borrador
                            </button>
                            <button
                              type="button"
                              className="btn btn-sm btn-primary min-h-11 motion-reduce:transition-none"
                              onClick={() => {
                                setPublishTarget(policy);
                                setEditor(null);
                              }}
                            >
                              Publicar
                            </button>
                          </>
                        ) : (
                          <button
                            type="button"
                            className="btn btn-sm min-h-11 motion-reduce:transition-none"
                            onClick={() => openCreate(policy)}
                          >
                            Nueva versión
                          </button>
                        )}
                      </span>
                    ) : (
                      <span className="text-sm text-base-content/60">Sólo lectura</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {publishTarget ? (
        <div role="group" aria-label="Confirmar publicación" className="alert alert-warning alert-soft">
          <div className="min-w-0 space-y-3">
            <p>
              ¿Publicar la versión {publishTarget.version} del período{" "}
              {publishTarget.period_label}? Se congela y cualquier cambio exige una versión nueva.
            </p>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                className="btn btn-sm btn-primary min-h-11 motion-reduce:transition-none"
                disabled={busy}
                onClick={() => void publish()}
              >
                Confirmar publicación
              </button>
              <button
                type="button"
                className="btn btn-sm min-h-11 motion-reduce:transition-none"
                disabled={busy}
                onClick={() => setPublishTarget(null)}
              >
                Cancelar
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {canAuthor && !editor ? (
        <div>
          <button
            type="button"
            className="btn min-h-11 motion-reduce:transition-none"
            onClick={() => openCreate()}
          >
            Nueva política
          </button>
        </div>
      ) : null}

      {editor && canAuthor ? (
        <div className="rounded-box border border-base-300 p-4">
          <h4 className="text-lg font-semibold">
            {editor.mode === "edit" ? "Editar borrador" : "Nueva política de período"}
          </h4>
          <div className="mt-3 grid gap-4 sm:grid-cols-2">
            <div className="space-y-1">
              <label className="label" htmlFor="f6-policy-period">
                Período de la política
              </label>
              <input
                id="f6-policy-period"
                className="input w-full"
                value={editor.period_label}
                onChange={(event) =>
                  setEditor((current) =>
                    current ? { ...current, period_label: event.target.value } : current,
                  )
                }
              />
            </div>
            <div className="space-y-1">
              <label className="label" htmlFor="f6-policy-recovery">
                Precedencia de recuperación
              </label>
              <select
                id="f6-policy-recovery"
                className="select w-full"
                value={editor.recovery_precedence}
                onChange={(event) =>
                  setEditor((current) =>
                    current ? { ...current, recovery_precedence: event.target.value } : current,
                  )
                }
              >
                {RECOVERY_PRECEDENCES.map((option) => (
                  <option key={option} value={option}>
                    {RECOVERY_PRECEDENCE_LABELS[option as RecoveryPrecedence]}
                  </option>
                ))}
              </select>
              <p className="text-xs text-base-content/70">
                La precedencia decide si la recuperación reemplaza a la original o si la original
                se conserva.
              </p>
            </div>
          </div>

          <fieldset className="mt-4 space-y-3">
            <legend className="text-sm font-semibold">Categorías y ponderaciones</legend>
            <p className="text-xs text-base-content/70">
              Usá categorías en minúsculas sin espacios (por ejemplo evaluaciones, tareas): el
              servidor las valida con esa forma. Los pesos suman 100 %.
            </p>
            {editor.weights.map((row, index) => (
              <div key={index} className="flex flex-wrap items-end gap-2">
                <div className="min-w-40 flex-1 space-y-1">
                  <label className="label" htmlFor={`f6-weight-category-${index}`}>
                    Categoría {index + 1}
                  </label>
                  <input
                    id={`f6-weight-category-${index}`}
                    className="input w-full"
                    value={row.category}
                    onChange={(event) => updateRow(index, { category: event.target.value })}
                  />
                </div>
                <div className="space-y-1">
                  <label className="label" htmlFor={`f6-weight-value-${index}`}>
                    Peso de la categoría {index + 1} en porcentaje
                  </label>
                  <input
                    id={`f6-weight-value-${index}`}
                    className="input w-32"
                    inputMode="decimal"
                    value={row.weight}
                    onChange={(event) => updateRow(index, { weight: event.target.value })}
                  />
                </div>
                <button
                  type="button"
                  className="btn btn-sm min-h-11 motion-reduce:transition-none"
                  disabled={editor.weights.length === 1}
                  aria-label={`Quitar categoría ${index + 1}`}
                  onClick={() =>
                    setEditor((current) =>
                      current
                        ? {
                            ...current,
                            weights: current.weights.filter((_, position) => position !== index),
                          }
                        : current,
                    )
                  }
                >
                  Quitar
                </button>
              </div>
            ))}
            <div>
              <button
                type="button"
                className="btn btn-sm min-h-11 motion-reduce:transition-none"
                onClick={() =>
                  setEditor((current) =>
                    current
                      ? {
                          ...current,
                          weights: [...current.weights, { category: "", weight: "" }],
                        }
                      : current,
                  )
                }
              >
                Agregar categoría
              </button>
            </div>
          </fieldset>

          <div className="mt-3 space-y-1 text-sm">
            <p role="status">Suma actual: {sum} %</p>
            {filled && Math.abs(sum - 100) >= 0.001 ? (
              <p className="text-error">
                Los pesos deben sumar 100 %. Revisá las ponderaciones antes de guardar.
              </p>
            ) : null}
            {!uniqueCategories ? (
              <p className="text-error">
                Las categorías no pueden repetirse ni quedar vacías.
              </p>
            ) : null}
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-2">
            <label className="label cursor-pointer gap-2">
              <input
                type="checkbox"
                className="checkbox"
                checked={editor.absent_as_zero}
                onChange={(event) =>
                  setEditor((current) =>
                    current ? { ...current, absent_as_zero: event.target.checked } : current,
                  )
                }
              />
              <span className="label-text">
                Tratar la ausencia como cero (sólo si la política lo declara)
              </span>
            </label>
          </div>

          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              className="btn btn-primary min-h-11 motion-reduce:transition-none"
              disabled={!canSave}
              onClick={() => void save()}
            >
              {editor.mode === "edit" ? "Guardar cambios" : "Guardar borrador"}
            </button>
            <button
              type="button"
              className="btn min-h-11 motion-reduce:transition-none"
              disabled={busy}
              onClick={() => setEditor(null)}
            >
              Cancelar
            </button>
          </div>
        </div>
      ) : null}

      {!canAuthor ? (
        <Note>
          <strong>Sólo lectura.</strong> Crear, editar y publicar políticas requiere el rol de
          administración; tu cuenta puede consultar las versiones y sus pesos.
        </Note>
      ) : null}
    </Panel>
  );
}
