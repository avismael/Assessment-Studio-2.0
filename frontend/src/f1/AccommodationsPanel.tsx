import { useState } from "react";

import { updateAccommodation } from "../api";
import type { Accommodation, Enrollment, Group } from "../api";
import { errorParts, fullName } from "../demo";
import type { ErrorParts } from "../demo";
import { EnrollmentsTable } from "./EnrollmentsTable";
import { ApiErrorAlert, GroupPicker, LoadingBlock, PanelNote, StatusNote } from "./shared";
import { useEnrollments } from "./useEnrollments";

export function AccommodationsPanel({
  tenantId,
  groups,
  selectedGroupId,
  onSelectGroup,
  canEdit,
}: {
  tenantId: string;
  groups: Group[];
  selectedGroupId: string;
  onSelectGroup: (groupId: string) => void;
  canEdit: boolean;
}) {
  const { enrollments, setEnrollments, loading, error, reload } = useEnrollments(
    tenantId,
    selectedGroupId,
  );
  const [busyStudentId, setBusyStudentId] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<ErrorParts | null>(null);
  const [status, setStatus] = useState<string | null>(null);

  async function save(enrollment: Enrollment, accommodation: Accommodation) {
    setBusyStudentId(enrollment.student_id);
    setSaveError(null);
    setStatus(null);
    try {
      const updated = await updateAccommodation(
        tenantId,
        selectedGroupId,
        enrollment.student_id,
        accommodation,
      );
      setEnrollments((current) =>
        current.map((row) => (row.student_id === updated.student_id ? updated : row)),
      );
      setStatus(`Adecuación guardada para ${fullName(enrollment)}.`);
    } catch (caught) {
      setSaveError(errorParts(caught));
    } finally {
      setBusyStudentId(null);
    }
  }

  return (
    <section aria-labelledby="accommodations-title" className="space-y-6">
      <div>
        <h2 id="accommodations-title" className="text-2xl font-bold tracking-tight">
          Adecuaciones
        </h2>
        <p className="mt-2 max-w-prose text-sm leading-relaxed text-base-content/70">
          Ajustá el tiempo extra (0–100 %) y la lectura en voz alta por estudiante. No hay campos
          de diagnóstico.
        </p>
      </div>

      <GroupPicker groups={groups} value={selectedGroupId} onChange={onSelectGroup} />

      <PanelNote>
        F1 guarda la configuración de la adecuación. Aplicarla a un intento real corresponde a F2.
        Esta vista no registra diagnósticos ni inferencias.
      </PanelNote>

      {canEdit ? null : (
        <PanelNote>
          Tu rol puede consultar las adecuaciones, pero no editarlas. Solo administración y
          docencia del grupo pueden guardar cambios.
        </PanelNote>
      )}

      {!selectedGroupId ? (
        <div className="alert">
          <p>Elegí un grupo para consultar su nómina.</p>
        </div>
      ) : loading ? (
        <LoadingBlock label="Cargando adecuaciones" />
      ) : error ? (
        <ApiErrorAlert error={error} onRetry={() => void reload()} />
      ) : (
        <div className="card border border-base-300 bg-base-100">
          <div className="card-body gap-4">
            <h3 className="card-title text-lg">Nómina y adecuaciones</h3>
            <EnrollmentsTable
              enrollments={enrollments}
              canEdit={canEdit}
              busyStudentId={busyStudentId}
              onSave={save}
            />
            {saveError ? <ApiErrorAlert error={saveError} /> : null}
            {status ? <StatusNote>{status}</StatusNote> : null}
          </div>
        </div>
      )}
    </section>
  );
}
