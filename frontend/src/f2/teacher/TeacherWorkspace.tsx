/**
 * F2 teacher workspace, mounted by the app shell for an authenticated staff
 * session. It never renders a login form: the parent owns access.
 *
 * Sections: question bank, assessments, assignments, live status, review and
 * audit. Secrecy rules: answer keys and PINs stay in component memory only.
 */

import { useEffect, useRef, useState } from "react";
import type { KeyboardEvent } from "react";

import type { Session } from "../../api";
import { roleLabel, tenantLabel, SYNTHETIC_WARNING } from "../../demo";
import { ensureStaffCsrf } from "./client";
import { AssessmentsPanel } from "./AssessmentsPanel";
import { AssignmentsPanel } from "./AssignmentsPanel";
import { AuditPanel } from "./AuditPanel";
import { QuestionBankPanel } from "./QuestionBankPanel";
import { ReviewPanel } from "./ReviewPanel";
import { StatusPanel } from "./StatusPanel";
import { ErrorAlert, LoadingBlock, NoteAlert } from "./shared";

const sections = [
  { id: "questions", label: "Banco de preguntas" },
  { id: "assessments", label: "Evaluaciones" },
  { id: "assignments", label: "Asignaciones" },
  { id: "status", label: "Panel de estado" },
  { id: "review", label: "Revisión" },
  { id: "audit", label: "Auditoría" },
] as const;

type SectionId = (typeof sections)[number]["id"];

export function TeacherWorkspace({ session }: { session: Session }) {
  const [ready, setReady] = useState(false);
  const [csrfError, setCsrfError] = useState<unknown>(null);
  const [attempt, setAttempt] = useState(0);
  const [active, setActive] = useState<SectionId>("questions");
  const [reviewAttemptId, setReviewAttemptId] = useState<string | undefined>(undefined);
  const [reviewKey, setReviewKey] = useState(0);
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const headingRef = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    let alive = true;
    ensureStaffCsrf().then(
      () => {
        if (!alive) return;
        setCsrfError(null);
        setReady(true);
      },
      (caught: unknown) => {
        if (!alive) return;
        setCsrfError(caught);
        setReady(false);
      },
    );
    return () => {
      alive = false;
    };
  }, [attempt]);

  function retryBootstrap() {
    setCsrfError(null);
    setAttempt((current) => current + 1);
  }

  function openReview(attemptId: string) {
    setReviewAttemptId(attemptId);
    setReviewKey((current) => current + 1);
    setActive("review");
  }

  function handleTabKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const last = sections.length - 1;
    let next: number | null = null;
    if (event.key === "ArrowRight") next = index === last ? 0 : index + 1;
    else if (event.key === "ArrowLeft") next = index === 0 ? last : index - 1;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = last;
    if (next === null) return;
    event.preventDefault();
    setActive(sections[next].id);
    tabRefs.current[next]?.focus();
  }

  return (
    <div className="space-y-8">
      <header className="space-y-6 print:hidden">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <span className="badge badge-outline">Fase 2 · vista previa</span>
            <h1 ref={headingRef} tabIndex={-1} className="mt-3 text-3xl font-bold tracking-tight sm:text-4xl">
              Espacio docente
            </h1>
            <p className="mt-2 text-sm text-base-content/70">
              {tenantLabel(session.tenant_id)} ·{" "}
              {session.roles.map((role) => roleLabel(role)).join(" · ")}
            </p>
          </div>
          <div className="max-w-sm text-sm leading-relaxed text-base-content/70">
            Autoría, publicación, asignación, revisión y auditoría del motor de evaluación.
          </div>
        </div>
        <div className="alert alert-warning alert-soft">
          <p>{SYNTHETIC_WARNING}</p>
        </div>
      </header>

      {!ready ? (
        <div className="space-y-4">
          {csrfError ? (
            <>
              <ErrorAlert error={csrfError} onRetry={retryBootstrap} />
              <NoteAlert>
                La sesión de personal debe estar activa en el panel. Esta pantalla no muestra un
                formulario de acceso: volvé a iniciar sesión desde el panel y recargá la página.
              </NoteAlert>
            </>
          ) : (
            <LoadingBlock label="Preparando el espacio docente" />
          )}
        </div>
      ) : (
        <>
          <div role="tablist" aria-label="Secciones del espacio docente" className="tabs tabs-box flex-wrap print:hidden">
            {sections.map((section, index) => {
              const selected = section.id === active;
              return (
                <button
                  key={section.id}
                  ref={(node) => {
                    tabRefs.current[index] = node;
                  }}
                  id={`f2-tab-${section.id}`}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  aria-controls={`f2-panel-${section.id}`}
                  tabIndex={selected ? 0 : -1}
                  className={`tab min-h-11 motion-reduce:transition-none${selected ? " tab-active" : ""}`}
                  onClick={() => setActive(section.id)}
                  onKeyDown={(event) => handleTabKeyDown(event, index)}
                >
                  {section.label}
                </button>
              );
            })}
          </div>

          <div
            role="tabpanel"
            id={`f2-panel-${active}`}
            aria-labelledby={`f2-tab-${active}`}
            tabIndex={0}
            className="pt-2"
          >
            {active === "questions" ? (
              <QuestionBankPanel tenantId={session.tenant_id} roles={session.roles} />
            ) : null}
            {active === "assessments" ? <AssessmentsPanel tenantId={session.tenant_id} roles={session.roles} /> : null}
            {active === "assignments" ? <AssignmentsPanel tenantId={session.tenant_id} roles={session.roles} /> : null}
            {active === "status" ? (
              <StatusPanel tenantId={session.tenant_id} onOpenReview={openReview} />
            ) : null}
            {active === "review" ? (
              <ReviewPanel
                key={`review-${reviewKey}`}
                tenantId={session.tenant_id}
                roles={session.roles}
                initialAttemptId={reviewAttemptId}
              />
            ) : null}
            {active === "audit" ? (
              <AuditPanel tenantId={session.tenant_id} roles={session.roles} />
            ) : null}
          </div>
        </>
      )}
    </div>
  );
}
