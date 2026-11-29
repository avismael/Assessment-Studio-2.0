/**
 * F5 workspace: paper variants, print-ready documents, answer sheets and
 * digitization.
 *
 * Mounted by the app shell at `/app/f5` inside an authenticated staff session.
 * The synthetic warning is part of the header so every tab states the same
 * boundary: only synthetic data, sheets carry no printed personal data, and the
 * browser never receives answer keys.
 */

import { useEffect, useState } from "react";
import type { KeyboardEvent } from "react";

import { listEnrollments } from "../api";
import type { Enrollment, Session } from "../api";
import { SYNTHETIC_WARNING, roleLabel, tenantLabel } from "../demo";
import { canWrite as canWriteRoles, listAssignments } from "../f2/teacher/client";
import type { Assignment } from "../f2/teacher/client";
import { ensureF5Csrf, listVariants } from "./client";
import type { Variant } from "./client";
import { DigitizePanel } from "./DigitizePanel";
import { PrintPanel } from "./PrintPanel";
import { VersionsPanel } from "./VersionsPanel";
import { EmptyState, F5Alert, LoadingBlock, Note } from "./shared";

type TabId = "versions" | "print" | "digitize";

const TABS: ReadonlyArray<{ id: TabId; label: string }> = [
  { id: "versions", label: "Versiones" },
  { id: "print", label: "Impresión" },
  { id: "digitize", label: "Digitación" },
];

function variantOrder(left: Variant, right: Variant): number {
  return left.label.localeCompare(right.label, "es-SV");
}

export function HybridWorkspace({ session }: { session: Session }) {
  const [assignments, setAssignments] = useState<Assignment[]>([]);
  const [assignmentId, setAssignmentId] = useState("");
  const [variantState, setVariantState] = useState<{
    key: string;
    variants: Variant[];
    enrollments: Enrollment[];
    error: unknown;
  }>({ key: "", variants: [], enrollments: [], error: null });
  const [boot, setBoot] = useState<"loading" | "ready" | "error">("loading");
  const [bootError, setBootError] = useState<unknown>(null);
  const [bootAttempt, setBootAttempt] = useState(0);
  const [reloadAttempt, setReloadAttempt] = useState(0);
  const [activeTab, setActiveTab] = useState<TabId>("versions");

  const writable = canWriteRoles(session.roles);
  const assignment = assignments.find((entry) => entry.id === assignmentId) ?? null;
  const variantKey = assignment ? `${assignment.id}:${reloadAttempt}` : "";
  const variantsLoading = assignment !== null && variantState.key !== variantKey;
  const variants = variantState.key === variantKey ? variantState.variants : [];
  const enrollments = variantState.key === variantKey ? variantState.enrollments : [];
  const variantsError = variantState.key === variantKey ? variantState.error : null;

  useEffect(() => {
    let active = true;
    ensureF5Csrf()
      .then(() => listAssignments(session.tenant_id))
      .then(
        (next) => {
          if (!active) return;
          setAssignments(next);
          setAssignmentId((current) =>
            current && next.some((entry) => entry.id === current)
              ? current
              : (next[0]?.id ?? ""),
          );
          setBootError(null);
          setBoot("ready");
        },
        (caught: unknown) => {
          if (!active) return;
          setBootError(caught);
          setBoot("error");
        },
      );
    return () => {
      active = false;
    };
  }, [session.tenant_id, bootAttempt]);

  useEffect(() => {
    if (!assignment) return;
    let active = true;
    Promise.all([
      listVariants(session.tenant_id, assignment.id),
      listEnrollments(session.tenant_id, assignment.group_id).catch(
        () => [] as Enrollment[],
      ),
    ]).then(
      ([nextVariants, nextEnrollments]) => {
        if (!active) return;
        setVariantState({
          key: variantKey,
          variants: [...nextVariants].sort(variantOrder),
          enrollments: nextEnrollments,
          error: null,
        });
      },
      (caught: unknown) => {
        if (!active) return;
        setVariantState({ key: variantKey, variants: [], enrollments: [], error: caught });
      },
    );
    return () => {
      active = false;
    };
  }, [session.tenant_id, variantKey, assignment]);

  function handleTabKey(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    event.preventDefault();
    const step = event.key === "ArrowRight" ? 1 : -1;
    const next = (index + step + TABS.length) % TABS.length;
    setActiveTab(TABS[next].id);
    document.getElementById(`f5-tab-${TABS[next].id}`)?.focus();
  }

  function mergeCreated(created: Variant[]) {
    setVariantState((current) => {
      if (current.key !== variantKey) return current;
      const merged = new Map(current.variants.map((variant) => [variant.id, variant]));
      for (const variant of created) merged.set(variant.id, variant);
      return { ...current, variants: [...merged.values()].sort(variantOrder) };
    });
  }

  return (
    <section aria-labelledby="f5-title" className="space-y-6">
      <header className="space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <span className="badge badge-outline">Fase 5 · vista previa</span>
            <h1 id="f5-title" className="mt-3 text-3xl font-bold tracking-tight sm:text-4xl">
              Papel, versiones y digitación
            </h1>
            <p className="mt-2 text-sm text-base-content/70">
              {tenantLabel(session.tenant_id)} ·{" "}
              {session.roles.map((role) => roleLabel(role)).join(" · ")}
            </p>
          </div>
          <div className="max-w-sm text-sm leading-relaxed text-base-content/70">
            Versiones A/B con mapeo congelado, impresión lista para PDF y digitación auditada de
            hojas de respuesta. La nota usa la misma regla que el flujo digital.
          </div>
        </div>

        <div role="note" className="alert alert-warning alert-soft">
          <div className="min-w-0 space-y-2 text-sm leading-relaxed">
            <p>
              <strong>Las hojas impresas no llevan datos personales.</strong> El código identifica
              la hoja y el estudiante se asocia en el sistema; la digitación exige una sesión de
              personal autenticada.
            </p>
            <p>
              <strong>Crear versiones no cambia la evaluación publicada.</strong> El mapeo de ítems
              y opciones queda congelado y es el mismo al imprimir y al corregir.
            </p>
            <p>
              <strong>El navegador nunca recibe claves de respuesta.</strong> El servidor califica y
              conserva cada revisión en la auditoría.
            </p>
            <p className="text-base-content/70">{SYNTHETIC_WARNING}</p>
          </div>
        </div>
      </header>

      {bootError ? (
        <F5Alert
          error={bootError}
          onRetry={() => {
            setBoot("loading");
            setBootAttempt((current) => current + 1);
          }}
        />
      ) : null}
      {boot === "loading" ? <LoadingBlock label="Preparando el espacio de papel" /> : null}

      {boot === "ready" ? (
        <>
          {assignments.length === 0 ? (
            <EmptyState>
              No hay asignaciones disponibles. Creá y publicá una asignación en el espacio docente
              para imprimir versiones y hojas.
            </EmptyState>
          ) : (
            <>
              <div className="flex flex-wrap items-end gap-3">
                <div className="space-y-2">
                  <label className="label" htmlFor="f5-assignment">
                    Asignación de trabajo
                  </label>
                  <select
                    id="f5-assignment"
                    className="select w-full sm:min-w-64"
                    value={assignmentId}
                    onChange={(event) => setAssignmentId(event.target.value)}
                  >
                    {assignments.map((entry) => (
                      <option key={entry.id} value={entry.id}>
                        {entry.code} · versión {entry.version}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {!writable ? (
                <Note>
                  <strong>Supervisión de solo lectura.</strong> Podés ver versiones, imprimir y
                  consultar hojas; crear versiones u hojas, asignar estudiantes y digitar quedan
                  reservados a docencia.
                </Note>
              ) : null}

              <div
                role="tablist"
                aria-label="Secciones de papel"
                className="tabs tabs-border flex-wrap"
              >
                {TABS.map((tab, index) => {
                  const selected = activeTab === tab.id;
                  return (
                    <button
                      key={tab.id}
                      type="button"
                      role="tab"
                      id={`f5-tab-${tab.id}`}
                      aria-selected={selected}
                      aria-controls={`f5-panel-${tab.id}`}
                      tabIndex={selected ? 0 : -1}
                      className={`tab min-h-11 motion-reduce:transition-none ${selected ? "tab-active font-semibold" : ""}`}
                      onClick={() => setActiveTab(tab.id)}
                      onKeyDown={(event) => handleTabKey(event, index)}
                    >
                      {tab.label}
                    </button>
                  );
                })}
              </div>

              {variantsError ? (
                <F5Alert
                  error={variantsError}
                  onRetry={() => setReloadAttempt((current) => current + 1)}
                />
              ) : null}
              {variantsLoading ? <LoadingBlock label="Cargando versiones y nómina" /> : null}

              <div
                role="tabpanel"
                id={`f5-panel-${activeTab}`}
                aria-labelledby={`f5-tab-${activeTab}`}
              >
                {activeTab === "versions" ? (
                  <VersionsPanel
                    tenantId={session.tenant_id}
                    assignment={assignment}
                    canWrite={writable}
                    variants={variants}
                    onCreated={mergeCreated}
                  />
                ) : null}
                {activeTab === "print" ? (
                  <PrintPanel
                    tenantId={session.tenant_id}
                    assignment={assignment}
                    canWrite={writable}
                    variants={variants}
                    enrollments={enrollments}
                  />
                ) : null}
                {activeTab === "digitize" ? (
                  <DigitizePanel tenantId={session.tenant_id} canWrite={writable} />
                ) : null}
              </div>
            </>
          )}
        </>
      ) : null}
    </section>
  );
}
