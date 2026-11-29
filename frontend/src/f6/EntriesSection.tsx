/**
 * F6 gradebook entries: filters, states, per-student totals and the manual
 * entry form.
 *
 * Absence is not zero. Only confirmed entries carry points and enter the
 * weighted grade; pending and absent entries stay listed apart and the totals
 * are the server's (`gradebook.api._totals`), never computed here.
 */

import { useCallback, useEffect, useState } from "react";

import type { Enrollment, Group } from "../api";
import { fullName, groupLabel } from "../demo";
import {
  ENTRY_SOURCES,
  ENTRY_SOURCE_LABELS,
  ENTRY_STATUSES,
  ENTRY_STATUS_LABELS,
  createEntry,
  formatPoints,
  listGradebook,
} from "./client";
import type {
  CreateEntryInput,
  EntrySource,
  EntryStatus,
  GradebookEntry,
  GradebookPolicy,
  GradebookView,
  StudentTotals,
} from "./client";
import {
  EmptyState,
  F6Alert,
  LoadingBlock,
  Note,
  Panel,
  StatusBadge,
  StatusLine,
} from "./shared";

interface EntriesSectionProps {
  tenantId: string;
  assignmentId: string;
  groupId: string;
  canWrite: boolean;
  policies: GradebookPolicy[];
  groups: Group[];
  enrollments: Enrollment[];
}

interface EntryForm {
  policy_id: string;
  student_id: string;
  period_label: string;
  category: string;
  source: EntrySource;
  label: string;
  points: string;
  max_points: string;
  status: EntryStatus;
  supersedes_id: string;
}

function blankForm(): EntryForm {
  return {
    policy_id: "",
    student_id: "",
    period_label: "",
    category: "",
    source: "manual",
    label: "",
    points: "",
    max_points: "",
    status: "pending",
    supersedes_id: "",
  };
}

function entryStudentName(entry: GradebookEntry, enrollments: Enrollment[]): string {
  const enrollment = enrollments.find((student) => student.student_id === entry.student_id);
  return enrollment ? fullName(enrollment) : `${entry.student_id.slice(0, 8)}…`;
}

function totalsStudentName(totals: StudentTotals, enrollments: Enrollment[]): string {
  const name = `${totals.first_name} ${totals.last_name}`.trim();
  if (name) return name;
  const enrollment = enrollments.find((student) => student.student_id === totals.student_id);
  return enrollment ? fullName(enrollment) : `${totals.student_id.slice(0, 8)}…`;
}

function Labelled({ values }: { values: string[] }) {
  if (values.length === 0) return <span className="text-base-content/60">—</span>;
  return <span>{values.join(" · ")}</span>;
}

function TotalsTable({
  totals,
  enrollments,
}: {
  totals: StudentTotals[];
  enrollments: Enrollment[];
}) {
  return (
    <div className="space-y-2">
      <h4 className="text-lg font-semibold">Totales por estudiante</h4>
      <div className="overflow-x-auto">
        <table className="table table-sm">
          <caption className="sr-only">
            Nota ponderada del servidor por estudiante con entradas pendientes y ausentes
            informadas aparte.
          </caption>
          <thead>
            <tr>
              <th scope="col">Estudiante</th>
              <th scope="col">Nota ponderada</th>
              <th scope="col">Nota final</th>
              <th scope="col">Confirmadas</th>
              <th scope="col">Pendientes</th>
              <th scope="col">Ausentes</th>
            </tr>
          </thead>
          <tbody>
            {totals.map((row) => (
              <tr key={row.student_id}>
                <th scope="row" className="whitespace-nowrap">
                  {totalsStudentName(row, enrollments)}
                </th>
                <td className="whitespace-nowrap font-semibold">{row.weighted ?? "—"}</td>
                <td className="whitespace-nowrap">{row.final ?? "—"}</td>
                <td className="whitespace-nowrap">{row.confirmed}</td>
                <td>
                  <Labelled values={row.pending} />
                </td>
                <td>
                  <Labelled values={row.absent} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-sm leading-relaxed text-base-content/70">
        La nota ponderada usa sólo entradas confirmadas: las pendientes no entran en el cálculo y
        las ausentes tampoco suman. La nota final queda vacía mientras exista una pendiente o una
        ausencia que la política no declare como cero.
      </p>
    </div>
  );
}

export function EntriesSection({
  tenantId,
  assignmentId,
  groupId,
  canWrite,
  policies,
  groups,
  enrollments,
}: EntriesSectionProps) {
  const [period, setPeriod] = useState("");
  const [student, setStudent] = useState("");
  const [group, setGroup] = useState(groupId);
  const [revision, setRevision] = useState(0);
  const [state, setState] = useState<{
    key: string;
    view: GradebookView | null;
    error: unknown;
  }>({ key: "", view: null, error: null });
  const [form, setForm] = useState<EntryForm>(blankForm);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [failure, setFailure] = useState<unknown>(null);

  const selectedPolicy = policies.find((policy) => policy.id === form.policy_id);
  const effectivePolicy = selectedPolicy ?? policies[0];
  const effectivePolicyId = form.policy_id || effectivePolicy?.id || "";
  const periodValue = form.period_label || effectivePolicy?.period_label || "";
  const categoryValue = form.category || effectivePolicy?.weights[0]?.category || "";

  const filterPeriod = period.trim() || policies[0]?.period_label || "";
  const requestKey = `${filterPeriod}|${student}|${group}|${revision}`;

  useEffect(() => {
    if (!filterPeriod) return;
    let active = true;
    const filters: { period: string; student?: string; group?: string } = {
      period: filterPeriod,
    };
    if (student) filters.student = student;
    if (group) filters.group = group;
    listGradebook(tenantId, filters).then(
      (view) => {
        if (!active) return;
        setState({ key: requestKey, view, error: null });
      },
      (caught: unknown) => {
        if (!active) return;
        setState({ key: requestKey, view: null, error: caught });
      },
    );
    return () => {
      active = false;
    };
  }, [tenantId, requestKey, filterPeriod, student, group]);

  const view = state.key === requestKey ? state.view : null;
  const error = state.key === requestKey ? state.error : null;
  const loading = filterPeriod !== "" && state.key !== requestKey;

  const reload = useCallback(() => {
    setRevision((current) => current + 1);
  }, []);

  const supersededOptions = (view?.entries ?? []).filter(
    (entry) => entry.status === "confirmed",
  );
  const maxPointsValue = Number(form.max_points.trim() === "" ? 0 : form.max_points);
  const formReady =
    canWrite &&
    form.student_id !== "" &&
    form.label.trim() !== "" &&
    categoryValue.trim() !== "" &&
    periodValue.trim() !== "" &&
    maxPointsValue > 0 &&
    (form.status !== "confirmed" || form.points.trim() !== "") &&
    (form.source !== "recovery" || form.supersedes_id !== "") &&
    !busy;

  function updateForm(patch: Partial<EntryForm>) {
    setForm((current) => ({ ...current, ...patch }));
  }

  async function submit() {
    if (!formReady) return;
    setBusy(true);
    setStatus(null);
    setFailure(null);
    const input: CreateEntryInput = {
      policy_id: effectivePolicyId || undefined,
      student_id: form.student_id,
      period_label: periodValue.trim(),
      category: categoryValue.trim(),
      source: form.source,
      assignment_id: form.source === "evaluation" ? assignmentId : undefined,
      label: form.label.trim(),
      points:
        form.status === "confirmed" && form.points.trim() !== ""
          ? Number(form.points)
          : null,
      max_points: maxPointsValue,
      status: form.status,
      supersedes_id: form.source === "recovery" ? form.supersedes_id : undefined,
    };
    try {
      const created = await createEntry(tenantId, input);
      setStatus(`Entrada registrada: ${created.label}.`);
      setForm((current) => ({
        ...current,
        label: "",
        points: "",
        max_points: "",
        supersedes_id: "",
        source: current.source === "recovery" ? "manual" : current.source,
        status: "pending",
      }));
      reload();
    } catch (caught) {
      setFailure(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel
      id="f6-entries-title"
      title="Entradas del libro"
      description="Evaluaciones, tareas manuales y recuperaciones por período y categoría. Los estados ausente, pendiente y confirmada se informan por separado."
    >
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="space-y-1">
          <label className="label" htmlFor="f6-entries-period">
            Período consultado
          </label>
          <input
            id="f6-entries-period"
            className="input w-full"
            value={period}
            placeholder={policies[0]?.period_label ?? "2026-1"}
            onChange={(event) => setPeriod(event.target.value)}
          />
        </div>
        <div className="space-y-1">
          <label className="label" htmlFor="f6-entries-student">
            Estudiante consultado
          </label>
          <select
            id="f6-entries-student"
            className="select w-full"
            value={student}
            onChange={(event) => setStudent(event.target.value)}
          >
            <option value="">Todo el grupo</option>
            {enrollments.map((enrollment) => (
              <option key={enrollment.student_id} value={enrollment.student_id}>
                {fullName(enrollment)}
              </option>
            ))}
          </select>
        </div>
        <div className="space-y-1">
          <label className="label" htmlFor="f6-entries-group">
            Grupo consultado
          </label>
          <select
            id="f6-entries-group"
            className="select w-full"
            value={group}
            onChange={(event) => setGroup(event.target.value)}
          >
            <option value="">Todos los grupos</option>
            {groups.map((entry) => (
              <option key={entry.id} value={entry.id}>
                {groupLabel(entry)}
              </option>
            ))}
          </select>
        </div>
      </div>

      {!filterPeriod ? (
        <EmptyState>
          Elegí el período del libro para consultar sus entradas y totales.
        </EmptyState>
      ) : null}

      {error ? <F6Alert error={error} onRetry={reload} /> : null}
      {loading ? <LoadingBlock label="Cargando entradas del libro" /> : null}

      {view ? (
        <>
          {view.entries.length === 0 ? (
            <EmptyState>
              No hay entradas para este período y estos filtros. Registrá una evaluación o una
              tarea manual.
            </EmptyState>
          ) : (
            <div className="overflow-x-auto">
              <table className="table table-sm">
                <caption className="sr-only">
                  Entradas del libro por estudiante, categoría, estado y recuperación.
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Estudiante</th>
                    <th scope="col">Categoría</th>
                    <th scope="col">Etiqueta</th>
                    <th scope="col">Puntos</th>
                    <th scope="col">Máximo</th>
                    <th scope="col">Estado</th>
                    <th scope="col">Origen</th>
                    <th scope="col">Recupera</th>
                  </tr>
                </thead>
                <tbody>
                  {view.entries.map((entry) => (
                    <tr key={entry.id}>
                      <th scope="row" className="whitespace-nowrap">
                        {entryStudentName(entry, enrollments)}
                      </th>
                      <td className="whitespace-nowrap">{entry.category}</td>
                      <td>{entry.label}</td>
                      <td className="whitespace-nowrap">{formatPoints(entry.points)}</td>
                      <td className="whitespace-nowrap">{formatPoints(entry.max_points)}</td>
                      <td>
                        <StatusBadge
                          status={entry.status}
                          label={ENTRY_STATUS_LABELS[entry.status as EntryStatus] ?? entry.status}
                        />
                      </td>
                      <td className="whitespace-nowrap">
                        {ENTRY_SOURCE_LABELS[entry.source as EntrySource] ?? entry.source}
                      </td>
                      <td className="whitespace-nowrap">
                        {entry.supersedes_id ? "Sí, conserva la original" : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {view.totals.length > 0 ? (
            <TotalsTable totals={view.totals} enrollments={enrollments} />
          ) : null}

          <Note>
            La nota definitiva usa sólo entradas confirmadas. Las pendientes y las ausentes se
            informan aparte y no valen cero. La ausencia no se convierte en cero salvo que la
            política publicada lo indique.
          </Note>
        </>
      ) : null}

      {failure ? <F6Alert error={failure} /> : null}
      {status ? <StatusLine>{status}</StatusLine> : null}

      {canWrite ? (
        <div className="rounded-box border border-base-300 p-4">
          <h4 className="text-lg font-semibold">Registrar una entrada manual</h4>
          <p className="mt-1 max-w-prose text-sm leading-relaxed text-base-content/70">
            Una tarea manual usa la misma política del período y la categoría debe existir en ella.
            Una recuperación referencia la entrada original: ambas quedan almacenadas y auditadas.
            Sólo una entrada confirmada lleva puntos.
          </p>
          <div className="mt-3 grid gap-4 sm:grid-cols-2">
            <div className="space-y-1">
              <label className="label" htmlFor="f6-entry-policy">
                Política del período
              </label>
              <select
                id="f6-entry-policy"
                className="select w-full"
                value={effectivePolicyId}
                onChange={(event) =>
                  updateForm({ policy_id: event.target.value, period_label: "", category: "" })
                }
              >
                <option value="">Sin política asociada</option>
                {policies.map((policy) => (
                  <option key={policy.id} value={policy.id}>
                    {policy.period_label} · versión {policy.version}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1">
              <label className="label" htmlFor="f6-entry-student">
                Estudiante de la entrada
              </label>
              <select
                id="f6-entry-student"
                className="select w-full"
                value={form.student_id}
                onChange={(event) => updateForm({ student_id: event.target.value })}
              >
                <option value="">Elegí un estudiante</option>
                {enrollments.map((enrollment) => (
                  <option key={enrollment.student_id} value={enrollment.student_id}>
                    {fullName(enrollment)}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1">
              <label className="label" htmlFor="f6-entry-period">
                Período de la entrada
              </label>
              <input
                id="f6-entry-period"
                className="input w-full"
                value={periodValue}
                onChange={(event) => updateForm({ period_label: event.target.value })}
              />
            </div>
            <div className="space-y-1">
              <label className="label" htmlFor="f6-entry-category">
                Categoría de la entrada
              </label>
              <input
                id="f6-entry-category"
                className="input w-full"
                list="f6-entry-categories"
                value={categoryValue}
                onChange={(event) => updateForm({ category: event.target.value })}
              />
              <datalist id="f6-entry-categories">
                {(effectivePolicy?.weights ?? []).map((weight) => (
                  <option key={weight.category} value={weight.category} />
                ))}
              </datalist>
              <p className="text-xs text-base-content/70">
                La categoría debe coincidir con la política: minúsculas, números, guion o guion
                bajo.
              </p>
            </div>
            <div className="space-y-1">
              <label className="label" htmlFor="f6-entry-source">
                Origen de la entrada
              </label>
              <select
                id="f6-entry-source"
                className="select w-full"
                value={form.source}
                onChange={(event) =>
                  updateForm({ source: event.target.value as EntrySource })
                }
              >
                {ENTRY_SOURCES.map((source) => (
                  <option key={source} value={source}>
                    {ENTRY_SOURCE_LABELS[source]}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1">
              <label className="label" htmlFor="f6-entry-label">
                Etiqueta de la entrada
              </label>
              <input
                id="f6-entry-label"
                className="input w-full"
                value={form.label}
                onChange={(event) => updateForm({ label: event.target.value })}
              />
            </div>
            <div className="space-y-1">
              <label className="label" htmlFor="f6-entry-points">
                Puntos obtenidos
              </label>
              <input
                id="f6-entry-points"
                className="input w-full"
                inputMode="decimal"
                disabled={form.status !== "confirmed"}
                value={form.points}
                onChange={(event) => updateForm({ points: event.target.value })}
              />
            </div>
            <div className="space-y-1">
              <label className="label" htmlFor="f6-entry-max">
                Puntos máximos
              </label>
              <input
                id="f6-entry-max"
                className="input w-full"
                inputMode="decimal"
                value={form.max_points}
                onChange={(event) => updateForm({ max_points: event.target.value })}
              />
            </div>
            <div className="space-y-1">
              <label className="label" htmlFor="f6-entry-status">
                Estado de la entrada
              </label>
              <select
                id="f6-entry-status"
                className="select w-full"
                value={form.status}
                onChange={(event) => updateForm({ status: event.target.value as EntryStatus })}
              >
                {ENTRY_STATUSES.map((entryStatus) => (
                  <option key={entryStatus} value={entryStatus}>
                    {ENTRY_STATUS_LABELS[entryStatus]}
                  </option>
                ))}
              </select>
              <p className="text-xs text-base-content/70">
                Las entradas pendientes y ausentes no llevan puntos y no entran en la nota.
              </p>
            </div>
            <div className="space-y-1">
              <label className="label" htmlFor="f6-entry-supersedes">
                Recupera la entrada
              </label>
              <select
                id="f6-entry-supersedes"
                className="select w-full"
                value={form.supersedes_id}
                disabled={form.source !== "recovery"}
                onChange={(event) => updateForm({ supersedes_id: event.target.value })}
              >
                <option value="">No recupera ninguna</option>
                {supersededOptions.map((entry) => (
                  <option key={entry.id} value={entry.id}>
                    {entryStudentName(entry, enrollments)} · {entry.label} ·{" "}
                    {formatPoints(entry.points)}
                  </option>
                ))}
              </select>
              <p className="text-xs text-base-content/70">
                Sólo el origen «Recuperación» referencia una entrada confirmada del mismo
                estudiante y período.
              </p>
            </div>
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-2">
            <button
              type="button"
              className="btn btn-primary min-h-11 motion-reduce:transition-none"
              disabled={!formReady}
              onClick={() => void submit()}
            >
              Registrar entrada
            </button>
            {form.source === "evaluation" ? (
              <span className="text-sm text-base-content/70">
                Se asocia a la asignación elegida y a su intento calificado.
              </span>
            ) : null}
          </div>
        </div>
      ) : null}

      {!canWrite ? (
        <Note>
          <strong>Tu rol consulta y exporta el libro</strong> y las políticas publicadas, pero no
          registra entradas ni crea políticas. La ausencia no se convierte en cero desde aquí.
        </Note>
      ) : null}
    </Panel>
  );
}
