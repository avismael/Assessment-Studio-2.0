/**
 * F6 gradebook section: versioned policies plus entries, states and totals.
 *
 * The gradebook is read-only for roles the backend does not authorize to write;
 * only docencia creates policies, publishes them or registers entries.
 */

import { useEffect, useState } from "react";

import { listEnrollments } from "../api";
import type { Enrollment, Group } from "../api";
import type { Assignment } from "../f2/teacher/client";
import { listPolicies } from "./client";
import type { GradebookPolicy } from "./client";
import { EntriesSection } from "./EntriesSection";
import { PolicySection } from "./PolicySection";
import { F6Alert, Note } from "./shared";

interface GradebookPanelProps {
  tenantId: string;
  assignment: Assignment;
  /** `admin` authors policies; `admin` and `teacher` register entries. */
  canAuthorPolicies: boolean;
  canWriteEntries: boolean;
  groups: Group[];
}

function upsertPolicy(current: GradebookPolicy[], policy: GradebookPolicy): GradebookPolicy[] {
  return current.some((entry) => entry.id === policy.id)
    ? current.map((entry) => (entry.id === policy.id ? policy : entry))
    : [...current, policy];
}

export function GradebookPanel({
  tenantId,
  assignment,
  canAuthorPolicies,
  canWriteEntries,
  groups,
}: GradebookPanelProps) {
  const [policies, setPolicies] = useState<GradebookPolicy[]>([]);
  const [policyError, setPolicyError] = useState<unknown>(null);
  const [policyLoading, setPolicyLoading] = useState(true);
  const [policyRevision, setPolicyRevision] = useState(0);
  const [enrollments, setEnrollments] = useState<Enrollment[]>([]);

  useEffect(() => {
    let active = true;
    listPolicies(tenantId).then(
      (next) => {
        if (!active) return;
        setPolicies(next);
        setPolicyError(null);
        setPolicyLoading(false);
      },
      (caught: unknown) => {
        if (!active) return;
        setPolicyError(caught);
        setPolicyLoading(false);
      },
    );
    return () => {
      active = false;
    };
  }, [tenantId, policyRevision]);

  function reloadPolicies() {
    setPolicyLoading(true);
    setPolicyRevision((current) => current + 1);
  }

  useEffect(() => {
    let active = true;
    listEnrollments(tenantId, assignment.group_id)
      .catch(() => [] as Enrollment[])
      .then((nextEnrollments) => {
        if (!active) return;
        setEnrollments(nextEnrollments);
      });
    return () => {
      active = false;
    };
  }, [tenantId, assignment.group_id]);

  function handleSaved(policy: GradebookPolicy) {
    setPolicies((current) => upsertPolicy(current, policy));
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 id="f6-gradebook-title" className="text-2xl font-bold tracking-tight">
          Libro del período
        </h2>
        <p className="mt-2 max-w-prose text-sm leading-relaxed text-base-content/70">
          Las notas salen sólo de entradas confirmadas. Las políticas son versionadas: publicar
          congela la versión y cualquier cambio exige una versión nueva. La ausencia no se convierte
          en cero salvo que la política publicada lo declare.
        </p>
      </div>

      {!canAuthorPolicies && !canWriteEntries ? (
        <Note tone="warning">
          <strong>Sólo lectura.</strong> Tu rol consulta políticas, períodos e indicadores; crear o
          publicar políticas queda reservado a administración y las entradas a docencia o
          administración.
        </Note>
      ) : null}

      {policyError ? (
        <F6Alert error={policyError} onRetry={reloadPolicies} />
      ) : null}

      <PolicySection
        tenantId={tenantId}
        canAuthor={canAuthorPolicies}
        policies={policies}
        loading={policyLoading}
        error={policyError}
        onReload={reloadPolicies}
        onSaved={handleSaved}
      />

      <EntriesSection
        tenantId={tenantId}
        assignmentId={assignment.id}
        groupId={assignment.group_id}
        canWrite={canWriteEntries}
        policies={policies}
        groups={groups}
        enrollments={enrollments}
      />
    </div>
  );
}
