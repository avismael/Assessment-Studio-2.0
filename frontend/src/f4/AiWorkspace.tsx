/**
 * F4 workspace: AI adapters, candidate review, rubric suggestions, the curated
 * library and the administration-only tenant AI settings tab.
 *
 * Mounted by the app shell at `/app/f4` inside an authenticated staff session.
 * The synthetic warning is part of the header so every tab states the same
 * boundary: the provider is disabled by default, no real student data may be
 * used, and the AI never decides a final grade.
 */

import { useEffect, useState } from "react";
import type { KeyboardEvent } from "react";

import { listSubjects } from "../api";
import type { Session, Subject } from "../api";
import { SYNTHETIC_WARNING, roleLabel, tenantLabel } from "../demo";
import { ensureAiCsrf } from "./client";
import { CandidatesPanel } from "./CandidatesPanel";
import { GenerationPanel } from "./GenerationPanel";
import { LibraryPanel } from "./LibraryPanel";
import { RubricPanel } from "./RubricPanel";
import { SettingsPanel } from "./SettingsPanel";
import { AiAlert, LoadingBlock } from "./shared";

type TabId = "generate" | "candidates" | "rubric" | "library" | "settings";

interface Tab {
  id: TabId;
  label: string;
  /** The configuration tab is administration-only; the rest stay unchanged. */
  adminOnly?: boolean;
}

const TABS: ReadonlyArray<Tab> = [
  { id: "generate", label: "Generar ítems" },
  { id: "candidates", label: "Revisar candidatos" },
  { id: "rubric", label: "Sugerir puntuación" },
  { id: "library", label: "Biblioteca curada" },
  { id: "settings", label: "Configuración", adminOnly: true },
];

export function AiWorkspace({ session }: { session: Session }) {
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [boot, setBoot] = useState<"loading" | "ready" | "error">("loading");
  const [bootError, setBootError] = useState<unknown>(null);
  const [bootAttempt, setBootAttempt] = useState(0);
  const [activeTab, setActiveTab] = useState<TabId>("generate");
  const [focusJobId, setFocusJobId] = useState<string | null>(null);

  const isAdmin = session.roles.includes("admin");
  const tabs = TABS.filter((tab) => !tab.adminOnly || isAdmin);

  useEffect(() => {
    let active = true;
    ensureAiCsrf()
      .then(() => listSubjects(session.tenant_id))
      .then(
        (next) => {
          if (!active) return;
          setSubjects(next);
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

  function handleTabKey(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    event.preventDefault();
    const step = event.key === "ArrowRight" ? 1 : -1;
    const next = (index + step + tabs.length) % tabs.length;
    setActiveTab(tabs[next].id);
    document.getElementById(`ai-tab-${tabs[next].id}`)?.focus();
  }

  function reviewJob(jobId: string) {
    setFocusJobId(jobId);
    setActiveTab("candidates");
  }

  return (
    <section aria-labelledby="ai-title" className="space-y-6">
      <header className="space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <span className="badge badge-outline">Fase 4 · vista previa</span>
            <h1 id="ai-title" className="mt-3 text-3xl font-bold tracking-tight sm:text-4xl">
              Asistente de IA y biblioteca
            </h1>
            <p className="mt-2 text-sm text-base-content/70">
              {tenantLabel(session.tenant_id)} ·{" "}
              {session.roles.map((role) => roleLabel(role)).join(" · ")}
            </p>
          </div>
          <div className="max-w-sm text-sm leading-relaxed text-base-content/70">
            Generación asistida, sugerencias de puntuación y contenidos curados. Todo queda como
            borrador hasta que una persona lo acepte o lo apruebe.
          </div>
        </div>

        <div role="note" className="alert alert-warning alert-soft">
          <div className="min-w-0 space-y-2 text-sm leading-relaxed">
            <p>
              <strong>El proveedor de IA está deshabilitado por defecto.</strong> La generación y la
              sugerencia de puntuación no son requisitos para rendir, entregar ni calificar.
            </p>
            <p>
              <strong>No uses datos reales de estudiantes.</strong> Esta vista previa trabaja solo
              con datos sintéticos.
            </p>
            <p>
              <strong>La IA nunca decide la nota final.</strong> El docente revisa y registra la
              calificación por el flujo manual auditado.
            </p>
            <p className="text-base-content/70">{SYNTHETIC_WARNING}</p>
          </div>
        </div>
      </header>

      {bootError ? (
        <AiAlert
          error={bootError}
          onRetry={() => {
            setBoot("loading");
            setBootAttempt((current) => current + 1);
          }}
        />
      ) : null}
      {boot === "loading" ? <LoadingBlock label="Preparando el asistente de IA" /> : null}

      {boot === "ready" ? (
        <>
          <div
            role="tablist"
            aria-label="Secciones del asistente"
            className="tabs tabs-border flex-wrap"
          >
            {tabs.map((tab, index) => {
              const selected = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  id={`ai-tab-${tab.id}`}
                  aria-selected={selected}
                  aria-controls={`ai-panel-${tab.id}`}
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

          <div
            role="tabpanel"
            id={`ai-panel-${activeTab}`}
            aria-labelledby={`ai-tab-${activeTab}`}
          >
            {activeTab === "generate" ? (
              <GenerationPanel
                tenantId={session.tenant_id}
                subjects={subjects}
                onReview={reviewJob}
              />
            ) : null}
            {activeTab === "candidates" ? (
              <CandidatesPanel
                tenantId={session.tenant_id}
                subjects={subjects}
                focusJobId={focusJobId}
                canDecide={session.roles.includes("teacher")}
              />
            ) : null}
            {activeTab === "rubric" ? (
              <RubricPanel tenantId={session.tenant_id} />
            ) : null}
            {activeTab === "library" ? (
              <LibraryPanel session={session} subjects={subjects} />
            ) : null}
            {activeTab === "settings" && isAdmin ? (
              <SettingsPanel tenantId={session.tenant_id} />
            ) : null}
          </div>
        </>
      ) : null}
    </section>
  );
}
