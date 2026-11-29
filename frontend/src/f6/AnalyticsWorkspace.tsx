/**
 * F6 workspace: analytics, gradebook, CSV export and review material.
 *
 * Mounted by the app shell at `/app/f6` inside an authenticated staff session.
 * The header states the same boundary on every tab: the official attempt is for
 * analytics only, a guarded indicator prints «No calculable» instead of a
 * number, absence is not zero, and nothing is published automatically.
 */

import { useEffect, useState } from "react";
import type { KeyboardEvent } from "react";

import { listGroups } from "../api";
import type { Group, Session } from "../api";
import { SYNTHETIC_WARNING, roleLabel, tenantLabel } from "../demo";
import { listAssignmentPanel, listAssignments } from "../f2/teacher/client";
import type { Assignment, PanelRow } from "../f2/teacher/client";
import { AnalyticsPanel } from "./AnalyticsPanel";
import { ExportPanel } from "./ExportPanel";
import { GradebookPanel } from "./GradebookPanel";
import { ReviewPanel } from "./ReviewPanel";
import {
  canAuthorPolicies,
  canCreateReviewDraft,
  canWriteEntries,
  ensureF6Csrf,
  isOfficialPolicy,
  readAnalytics,
} from "./client";
import type { AnalyticsView, OfficialPolicy } from "./client";
import { EmptyState, F6Alert, LoadingBlock } from "./shared";

type TabId = "analytics" | "gradebook" | "export" | "review";

const TABS: ReadonlyArray<{ id: TabId; label: string }> = [
  { id: "analytics", label: "Analítica" },
  { id: "gradebook", label: "Libro" },
  { id: "export", label: "Exportación" },
  { id: "review", label: "Repaso" },
];

export function AnalyticsWorkspace({ session }: { session: Session }) {
  const [assignments, setAssignments] = useState<Assignment[]>([]);
  const [groups, setGroups] = useState<Group[]>([]);
  const [assignmentId, setAssignmentId] = useState("");
  const [policy, setPolicy] = useState<OfficialPolicy>("last");
  const [attemptId, setAttemptId] = useState("");
  const [boot, setBoot] = useState<"loading" | "ready" | "error">("loading");
  const [bootError, setBootError] = useState<unknown>(null);
  const [bootAttempt, setBootAttempt] = useState(0);
  const [revision, setRevision] = useState(0);
  const [activeTab, setActiveTab] = useState<TabId>("analytics");
  const [attemptState, setAttemptState] = useState<{
    key: string;
    rows: PanelRow[];
  }>({ key: "", rows: [] });
  const [analyticsState, setAnalyticsState] = useState<{
    key: string;
    view: AnalyticsView | null;
    error: unknown;
  }>({ key: "", view: null, error: null });

  const authorPolicies = canAuthorPolicies(session.roles);
  const writeEntries = canWriteEntries(session.roles);
  const createReviewDraft = canCreateReviewDraft(session.roles);
  const assignment = assignments.find((entry) => entry.id === assignmentId) ?? null;
  const needsAttempt = policy === "selected" && attemptId === "";

  const attemptsKey = assignment ? `${assignment.id}:${revision}` : "";
  const attempts =
    attemptState.key === attemptsKey
      ? attemptState.rows.filter((row) => row.attempt_id !== null)
      : [];
  const attemptsLoading =
    policy === "selected" && assignment !== null && attemptState.key !== attemptsKey;

  const analyticsKey =
    assignment && !needsAttempt
      ? `${assignment.id}|${policy}|${attemptId}|${revision}`
      : "";
  const analytics =
    analyticsKey !== "" && analyticsState.key === analyticsKey ? analyticsState.view : null;
  const analyticsError =
    analyticsKey !== "" && analyticsState.key === analyticsKey ? analyticsState.error : null;
  const analyticsLoading = analyticsKey !== "" && analyticsState.key !== analyticsKey;

  useEffect(() => {
    let active = true;
    ensureF6Csrf()
      .then(() =>
        Promise.all([
          listAssignments(session.tenant_id),
          listGroups(session.tenant_id).catch(() => [] as Group[]),
        ]),
      )
      .then(
        ([nextAssignments, nextGroups]) => {
          if (!active) return;
          setAssignments(nextAssignments);
          setGroups(nextGroups);
          setAssignmentId((current) =>
            current && nextAssignments.some((entry) => entry.id === current)
              ? current
              : (nextAssignments[0]?.id ?? ""),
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
    if (policy !== "selected" || !assignment) return;
    let active = true;
    listAssignmentPanel(session.tenant_id, assignment.id).then(
      (rows) => {
        if (!active) return;
        setAttemptState({ key: attemptsKey, rows });
      },
      () => {
        if (!active) return;
        setAttemptState({ key: attemptsKey, rows: [] });
      },
    );
    return () => {
      active = false;
    };
  }, [policy, assignment, attemptsKey, session.tenant_id]);

  useEffect(() => {
    if (!assignment || needsAttempt) return;
    let active = true;
    readAnalytics(session.tenant_id, assignment.id, {
      policy,
      attemptId: attemptId || null,
    }).then(
      (view) => {
        if (!active) return;
        setAnalyticsState({ key: analyticsKey, view, error: null });
      },
      (caught: unknown) => {
        if (!active) return;
        setAnalyticsState({ key: analyticsKey, view: null, error: caught });
      },
    );
    return () => {
      active = false;
    };
  }, [session.tenant_id, assignment, analyticsKey, needsAttempt, policy, attemptId]);

  function handleTabKey(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    event.preventDefault();
    const step = event.key === "ArrowRight" ? 1 : -1;
    const next = (index + step + TABS.length) % TABS.length;
    setActiveTab(TABS[next].id);
    document.getElementById(`f6-tab-${TABS[next].id}`)?.focus();
  }

  return (
    <section aria-labelledby="f6-title" className="space-y-6">
      <header className="space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <span className="badge badge-outline">Fase 6 · vista previa</span>
            <h1 id="f6-title" className="mt-3 text-3xl font-bold tracking-tight sm:text-4xl">
              Libro, analítica y repaso
            </h1>
            <p className="mt-2 text-sm text-base-content/70">
              {tenantLabel(session.tenant_id)} ·{" "}
              {session.roles.map((role) => roleLabel(role)).join(" · ")}
            </p>
          </div>
          <div className="max-w-sm text-sm leading-relaxed text-base-content/70">
            Indicadores con denominador visible, libro por período con políticas versionadas,
            exportación filtrada y material de repaso que queda en borrador.
          </div>
        </div>

        <div role="note" className="alert alert-warning alert-soft">
          <div className="min-w-0 space-y-2 text-sm leading-relaxed">
            <p>
              <strong>El intento oficial sólo se usa para analítica.</strong> La política de último,
              mejor o seleccionado nunca reescribe una nota almacenada ni una revisión.
            </p>
            <p>
              <strong>Un indicador sin denominador válido no se muestra como número.</strong> La
              pantalla dice «No calculable» y el motivo; el alfa de Cronbach no prueba validez y en
              muestras pequeñas es inestable.
            </p>
            <p>
              <strong>La ausencia no es cero.</strong> Sólo una regla publicada puede convertirla en
              cero, y las notas definitivas usan únicamente entradas confirmadas.
            </p>
            <p>
              <strong>Nada se publica automáticamente.</strong> El repaso crea un borrador que
              referencia versiones y no incluye claves de respuesta.
            </p>
            <p className="text-base-content/70">{SYNTHETIC_WARNING}</p>
          </div>
        </div>
      </header>

      {bootError ? (
        <F6Alert
          error={bootError}
          onRetry={() => {
            setBoot("loading");
            setBootAttempt((current) => current + 1);
          }}
        />
      ) : null}
      {boot === "loading" ? <LoadingBlock label="Preparando el libro y la analítica" /> : null}

      {boot === "ready" ? (
        <>
          {assignments.length === 0 ? (
            <EmptyState>
              No hay asignaciones disponibles. Publicá una asignación en el espacio docente para
              analizar sus intentos y armar el libro del período.
            </EmptyState>
          ) : (
            <>
              <div className="flex flex-wrap items-end gap-3">
                <div className="space-y-2">
                  <label className="label" htmlFor="f6-assignment">
                    Asignación de trabajo
                  </label>
                  <select
                    id="f6-assignment"
                    className="select w-full sm:min-w-64"
                    value={assignmentId}
                    onChange={(event) => {
                      setAssignmentId(event.target.value);
                      setAttemptId("");
                    }}
                  >
                    {assignments.map((entry) => (
                      <option key={entry.id} value={entry.id}>
                        {entry.code} · versión {entry.version}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div
                role="tablist"
                aria-label="Secciones del libro y la analítica"
                className="tabs tabs-border flex-wrap"
              >
                {TABS.map((tab, index) => {
                  const selectedTab = activeTab === tab.id;
                  return (
                    <button
                      key={tab.id}
                      type="button"
                      role="tab"
                      id={`f6-tab-${tab.id}`}
                      aria-selected={selectedTab}
                      aria-controls={`f6-panel-${tab.id}`}
                      tabIndex={selectedTab ? 0 : -1}
                      className={`tab min-h-11 motion-reduce:transition-none ${selectedTab ? "tab-active font-semibold" : ""}`}
                      onClick={() => setActiveTab(tab.id)}
                      onKeyDown={(event) => handleTabKey(event, index)}
                    >
                      {tab.label}
                    </button>
                  );
                })}
              </div>

              <div
                role="tabpanel"
                id={`f6-panel-${activeTab}`}
                aria-labelledby={`f6-tab-${activeTab}`}
              >
                {activeTab === "analytics" ? (
                  <AnalyticsPanel
                    analytics={analytics}
                    loading={analyticsLoading}
                    error={analyticsError}
                    policy={policy}
                    onPolicyChange={(next) => {
                      if (!isOfficialPolicy(next)) return;
                      setPolicy(next);
                      if (next !== "selected") setAttemptId("");
                    }}
                    attemptId={attemptId}
                    onAttemptChange={setAttemptId}
                    attempts={attempts}
                    attemptsLoading={attemptsLoading}
                    needsAttempt={needsAttempt}
                    onReload={() => setRevision((current) => current + 1)}
                  />
                ) : null}
                {activeTab === "gradebook" && assignment ? (
                  <GradebookPanel
                    tenantId={session.tenant_id}
                    assignment={assignment}
                    canAuthorPolicies={authorPolicies}
                    canWriteEntries={writeEntries}
                    groups={groups}
                  />
                ) : null}
                {activeTab === "export" && assignment ? (
                  <ExportPanel
                    tenantId={session.tenant_id}
                    assignment={assignment}
                    groups={groups}
                    canWrite={writeEntries}
                  />
                ) : null}
                {activeTab === "review" && assignment ? (
                  <ReviewPanel
                    tenantId={session.tenant_id}
                    assignment={assignment}
                    analytics={analytics}
                    canCreate={createReviewDraft}
                  />
                ) : null}
              </div>

              <p className="text-sm text-base-content/70">
                El navegador no calcula notas: muestra lo que el servidor confirma para el intento
                oficial elegido.
              </p>
            </>
          )}
        </>
      ) : null}
    </section>
  );
}
