import { useCallback, useEffect, useRef, useState } from "react";
import type { KeyboardEvent, RefObject } from "react";
import { Link } from "react-router";

import { listGroups, listSubjects } from "../api";
import type { Group, Session, Subject } from "../api";
import {
  canManageCurriculum,
  canManageGroups,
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
import { ApiErrorAlert } from "./shared";

const baseTabs = [
  { id: "groups", label: "Grupos" },
  { id: "roster", label: "Nómina" },
  { id: "accommodations", label: "Adecuaciones" },
  { id: "curriculum", label: "Currículo" },
] as const;

const invitationsTab = { id: "invitations", label: "Invitaciones" } as const;

type TabId = (typeof baseTabs)[number]["id"] | "invitations";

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
          <div className="flex flex-col items-start gap-3 sm:items-end">
            <div className="flex flex-wrap gap-2" aria-label="Roles de la sesión">
              {session.roles.map((role) => (
                <span key={role} className={`badge ${roleBadges[role] ?? "badge-neutral"}`}>
                  {roleLabel(role)}
                </span>
              ))}
            </div>
            <Link
              to="/app/f2"
              className="btn btn-primary min-h-11 motion-reduce:transition-none"
            >
              Espacio docente F2
            </Link>
            <Link
              to="/app/f3"
              className="btn btn-outline min-h-11 motion-reduce:transition-none"
            >
              Soporte en vivo F3
            </Link>
            <Link
              to="/app/f4"
              className="btn btn-outline min-h-11 motion-reduce:transition-none"
            >
              IA y biblioteca F4
            </Link>
            <Link
              to="/app/f5"
              className="btn btn-outline min-h-11 motion-reduce:transition-none"
            >
              Papel y QR F5
            </Link>
            <Link
              to="/app/f6"
              className="btn btn-outline min-h-11 motion-reduce:transition-none"
            >
              Libro y analítica F6
            </Link>
            <Link
              to="/app/f7"
              className="btn btn-outline min-h-11 motion-reduce:transition-none"
            >
              Classroom y PWA F7
            </Link>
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
