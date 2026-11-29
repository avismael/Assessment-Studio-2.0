import { useCallback, useEffect, useRef, useState } from "react";
import type { KeyboardEvent, RefObject } from "react";
import { Link } from "react-router";

import { listGroups, listSubjects } from "../api";
import type { Group, Session, Subject } from "../api";
import {
  canManageCurriculum,
  canManageGroups,
  canManageSubjects,
  canManageInvitations,
  canReadAllGroups,
  roleLabel,
  tenantLabel,
  SYNTHETIC_WARNING,
} from "../demo";
import { AccommodationsPanel } from "./AccommodationsPanel";
import { CurriculumPanel } from "./CurriculumPanel";
import { GroupsPanel } from "./GroupsPanel";
import { InvitationsPanel } from "./InvitationsPanel";
import { RosterPanel } from "./RosterPanel";
import { SubjectsPanel } from "./SubjectsPanel";
import { ApiErrorAlert } from "./shared";

const baseTabs = [
  { id: "subjects", label: "Materias" },
  { id: "groups", label: "Grupos" },
  { id: "roster", label: "Nómina" },
  { id: "accommodations", label: "Adecuaciones" },
  { id: "curriculum", label: "Currículo" },
] as const;

const invitationsTab = { id: "invitations", label: "Invitaciones" } as const;

type TabId = (typeof baseTabs)[number]["id"] | "invitations";

const WORKSPACES = [
  {
    to: "/app/f2",
    name: "Evaluaciones",
    description: "Preguntas, publicación versionada y asignaciones con PIN por estudiante.",
    phase: "Fase 2",
  },
  {
    to: "/app/f3",
    name: "Soporte en vivo",
    description: "Estado técnico, incidencias deduplicadas, mensajes y comandos auditados.",
    phase: "Fase 3",
  },
  {
    to: "/app/f4",
    name: "Asistente de IA",
    description: "Generación asistida con aprobación docente y biblioteca curada.",
    phase: "Fase 4",
  },
  {
    to: "/app/f5",
    name: "Papel y QR",
    description: "Versiones A/B, impresión con hoja de respuestas y digitación auditada.",
    phase: "Fase 5",
  },
  {
    to: "/app/f6",
    name: "Libro y analítica",
    description: "Notas por período, indicadores con guardas y material de repaso.",
    phase: "Fase 6",
  },
  {
    to: "/app/f7",
    name: "Classroom y app instalable",
    description: "Integración opcional deshabilitada por defecto y aplicación instalable.",
    phase: "Fase 7",
  },
] as const;

const roleBadges: Record<string, string> = {
  admin: "badge-primary",
  teacher: "badge-accent",
  director: "badge-secondary",
};

export function Dashboard({
  session,
  headingRef,
  onLogout,
  loggingOut,
}: {
  session: Session;
  headingRef: RefObject<HTMLHeadingElement | null>;
  onLogout: () => void;
  loggingOut: boolean;
}) {
  const [activeTab, setActiveTab] = useState<TabId>("groups");
  const [groups, setGroups] = useState<Group[]>([]);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [selectedGroupId, setSelectedGroupId] = useState("");
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [revision, setRevision] = useState(0);
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);

  const canManageGroupsHere = canManageGroups(session.roles);
  const canManageInvitationsHere = canManageInvitations(session.roles);
  const visibleTabs = canManageInvitationsHere ? [...baseTabs, invitationsTab] : baseTabs;

  useEffect(() => {
    let active = true;
    Promise.all([listGroups(session.tenant_id), listSubjects(session.tenant_id)]).then(
      ([nextGroups, nextSubjects]) => {
        if (!active) return;
        setGroups(nextGroups);
        setSubjects(nextSubjects);
        setSelectedGroupId((current) =>
          nextGroups.some((group) => group.id === current) ? current : (nextGroups[0]?.id ?? ""),
        );
        setLoadError(null);
        setLoading(false);
      },
      (caught: unknown) => {
        if (!active) return;
        setLoadError(caught);
        setLoading(false);
      },
    );
    return () => {
      active = false;
    };
  }, [session.tenant_id, revision]);

  const reload = useCallback(() => {
    setLoading(true);
    setRevision((current) => current + 1);
  }, []);

  function handleSubjectCreated(created: Subject) {
    setSubjects((current) => {
      const next = current.filter((subject) => subject.id !== created.id);
      return [...next, created].sort((a, b) => a.name.localeCompare(b.name, "es"));
    });
    setRevision((current) => current + 1);
  }

  function handleGroupCreated(created: Group) {
    setSelectedGroupId(created.id);
    setLoading(true);
    setRevision((current) => current + 1);
  }

  function handleTabKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const last = visibleTabs.length - 1;
    let next: number | null = null;
    if (event.key === "ArrowRight") next = index === last ? 0 : index + 1;
    else if (event.key === "ArrowLeft") next = index === 0 ? last : index - 1;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = last;
    if (next === null) return;
    event.preventDefault();
    setActiveTab(visibleTabs[next].id);
    tabRefs.current[next]?.focus();
  }

  return (
    <div className="space-y-8">
      <header className="space-y-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <span className="badge badge-outline">Vista previa F1</span>
            <h1
              ref={headingRef}
              tabIndex={-1}
              className="mt-3 text-3xl font-bold tracking-tight sm:text-4xl"
            >
              Panel de la demo
            </h1>
            <p className="mt-2 text-sm text-base-content/70">
              {tenantLabel(session.tenant_id)}
              {canReadAllGroups(session.roles) ? " · vista de toda la institución" : ""}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3 sm:justify-end">
            <div className="flex flex-wrap gap-2" aria-label="Roles de la sesión">
              {session.roles.map((role) => (
                <span key={role} className={`badge ${roleBadges[role] ?? "badge-neutral"}`}>
                  {roleLabel(role)}
                </span>
              ))}
            </div>
            <button
              type="button"
              onClick={onLogout}
              disabled={loggingOut}
              className="btn btn-outline min-h-11 motion-reduce:transition-none"
            >
              {loggingOut ? (
                <span className="loading loading-spinner loading-sm" aria-hidden="true" />
              ) : null}
              Cerrar sesión
            </button>
          </div>
        </div>
        <div className="alert alert-warning alert-soft">
          <p>{SYNTHETIC_WARNING}</p>
        </div>
      </header>

      <section aria-labelledby="workspaces-title" className="space-y-4">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 id="workspaces-title" className="text-xl font-bold tracking-tight">
            Espacios de trabajo
          </h2>
          <p className="text-sm text-base-content/70">
            Seis espacios para preparar, aplicar y revisar.
          </p>
        </div>
        <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {WORKSPACES.map((workspace) => (
            <li key={workspace.to}>
              <Link
                to={workspace.to}
                className="card h-full border border-base-300 bg-base-100 transition-colors hover:border-primary focus-visible:border-primary motion-reduce:transition-none"
              >
                <div className="card-body gap-2">
                  <h3 className="card-title text-lg">{workspace.name}</h3>
                  <p className="text-sm leading-relaxed text-base-content/80">
                    {workspace.description}
                  </p>
                  <p className="mt-auto pt-2 text-xs text-base-content/60">{workspace.phase}</p>
                </div>
              </Link>
            </li>
          ))}
        </ul>
      </section>

      {loadError ? <ApiErrorAlert error={loadError} onRetry={reload} /> : null}

      <div className="space-y-6">
        <div role="tablist" aria-label="Secciones de la demo" className="tabs tabs-box flex-wrap">
          {visibleTabs.map((tab, index) => {
            const selected = tab.id === activeTab;
            return (
              <button
                key={tab.id}
                ref={(node) => {
                  tabRefs.current[index] = node;
                }}
                id={`tab-${tab.id}`}
                type="button"
                role="tab"
                aria-selected={selected}
                aria-controls={`panel-${tab.id}`}
                tabIndex={selected ? 0 : -1}
                className={`tab min-h-11 motion-reduce:transition-none${selected ? " tab-active" : ""}`}
                onClick={() => setActiveTab(tab.id)}
                onKeyDown={(event) => handleTabKeyDown(event, index)}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        <div
          role="tabpanel"
          id={`panel-${activeTab}`}
          aria-labelledby={`tab-${activeTab}`}
          tabIndex={0}
          className="pt-2"
        >
          {activeTab === "subjects" ? (
            <SubjectsPanel
              tenantId={session.tenant_id}
              subjects={subjects}
              loading={loading}
              canManage={canManageSubjects(session.roles)}
              onCreated={handleSubjectCreated}
            />
          ) : null}
          {activeTab === "groups" ? (
            <GroupsPanel
              tenantId={session.tenant_id}
              groups={groups}
              subjects={subjects}
              loading={loading}
              canManage={canManageGroupsHere}
              isTeacher={session.roles.includes("teacher") && !session.roles.includes("admin")}
              onCreated={handleGroupCreated}
            />
          ) : null}
          {activeTab === "roster" ? (
            <RosterPanel
              key={selectedGroupId}
              tenantId={session.tenant_id}
              groups={groups}
              selectedGroupId={selectedGroupId}
              onSelectGroup={setSelectedGroupId}
              canImport={canManageGroupsHere}
            />
          ) : null}
          {activeTab === "accommodations" ? (
            <AccommodationsPanel
              key={selectedGroupId}
              tenantId={session.tenant_id}
              groups={groups}
              selectedGroupId={selectedGroupId}
              onSelectGroup={setSelectedGroupId}
              canEdit={canManageGroupsHere}
            />
          ) : null}
          {activeTab === "curriculum" ? (
            <CurriculumPanel
              tenantId={session.tenant_id}
              subjects={subjects}
              canEditLabel={canManageCurriculum(session.roles)}
            />
          ) : null}
          {activeTab === "invitations" && canManageInvitationsHere ? (
            <InvitationsPanel tenantId={session.tenant_id} />
          ) : null}
        </div>
      </div>
    </div>
  );
}
