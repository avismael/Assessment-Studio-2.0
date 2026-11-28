import { useState } from "react";
import type { FormEvent } from "react";

import { createGroup } from "../api";
import type { Group, Subject } from "../api";
import { errorParts, groupLabel } from "../demo";
import type { ErrorParts } from "../demo";
import { ApiErrorAlert, LoadingBlock, PanelNote, StatusNote } from "./shared";

const currentYear = new Date().getFullYear();

export function GroupsPanel({
  tenantId,
  groups,
  subjects,
  loading,
  canManage,
  isTeacher,
  onCreated,
}: {
  tenantId: string;
  groups: Group[];
  subjects: Subject[];
  loading: boolean;
  canManage: boolean;
  isTeacher: boolean;
  onCreated: (group: Group) => Promise<void> | void;
}) {
  const [subjectId, setSubjectId] = useState("");
  const [year, setYear] = useState(String(currentYear));
  const [grade, setGrade] = useState("");
  const [section, setSection] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ErrorParts | null>(null);
  const [status, setStatus] = useState<string | null>(null);

  const effectiveSubjectId = subjectId || subjects[0]?.id || "";
  const subjectName = (id: string) => {
    const subject = subjects.find((candidate) => candidate.id === id);
    return subject ? `${subject.name} (${subject.code})` : id;
  };

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setStatus(null);
    if (!effectiveSubjectId) return setError({ code: null, message: "Elegí una materia." });
    const schoolYear = Number(year);
    if (!Number.isInteger(schoolYear) || schoolYear < 1 || schoolYear > 9999) {
      return setError({
        code: null,
        message: "El año debe ser un número entero entre 1 y 9999.",
      });
    }
    if (!grade.trim() || grade.trim().length > 32) {
      return setError({ code: null, message: "El grado es obligatorio y admite hasta 32 caracteres." });
    }
    if (!section.trim() || section.trim().length > 32) {
      return setError({
        code: null,
        message: "La sección es obligatoria y admite hasta 32 caracteres.",
      });
    }

    setError(null);
    setBusy(true);
    try {
      const created = await createGroup(tenantId, {
        subject_id: effectiveSubjectId,
        school_year: schoolYear,
        grade: grade.trim(),
        section: section.trim(),
      });
      setGrade("");
      setSection("");
      setStatus("Grupo creado.");
      await onCreated(created);
    } catch (caught) {
      setError(errorParts(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="groups-title" className="space-y-6">
      <div>
        <h2 id="groups-title" className="text-2xl font-bold tracking-tight">
          Grupos
        </h2>
        <p className="mt-2 max-w-prose text-sm leading-relaxed text-base-content/70">
          {isTeacher
            ? "Como docente, ves solo los grupos que creaste. Podés crear grupos con una materia existente."
            : "Administración y dirección ven todos los grupos. Docencia ve solo los propios."}
        </p>
      </div>

      {canManage ? (
        <form onSubmit={submit} className="card border border-base-300 bg-base-100">
          <div className="card-body gap-4">
            <h3 className="card-title text-lg">Crear grupo</h3>
            <fieldset className="fieldset gap-4">
              <legend className="fieldset-legend">Datos del grupo</legend>
              <div>
                <label htmlFor="group-subject" className="label">
                  Materia
                </label>
                <select
                  id="group-subject"
                  className="select min-h-11 w-full"
                  value={effectiveSubjectId}
                  onChange={(event) => setSubjectId(event.target.value)}
                >
                  {subjects.length === 0 ? <option value="">Sin materias disponibles</option> : null}
                  {subjects.map((subject) => (
                    <option key={subject.id} value={subject.id}>
                      {subject.name} ({subject.code})
                    </option>
                  ))}
                </select>
              </div>
              <div className="grid gap-4 sm:grid-cols-3">
                <div>
                  <label htmlFor="group-year" className="label">
                    Año
                  </label>
                  <input
                    id="group-year"
                    type="number"
                    min={1}
                    max={9999}
                    inputMode="numeric"
                    className="input min-h-11 w-full"
                    value={year}
                    onChange={(event) => setYear(event.target.value)}
                  />
                </div>
                <div>
                  <label htmlFor="group-grade" className="label">
                    Grado
                  </label>
                  <input
                    id="group-grade"
                    type="text"
                    maxLength={32}
                    className="input min-h-11 w-full"
                    value={grade}
                    onChange={(event) => setGrade(event.target.value)}
                  />
                </div>
                <div>
                  <label htmlFor="group-section" className="label">
                    Sección
                  </label>
                  <input
                    id="group-section"
                    type="text"
                    maxLength={32}
                    className="input min-h-11 w-full"
                    value={section}
                    onChange={(event) => setSection(event.target.value)}
                  />
                </div>
              </div>
              <button
                type="submit"
                className="btn btn-primary min-h-11 w-full sm:w-auto motion-reduce:transition-none"
                disabled={busy}
              >
                {busy ? <span className="loading loading-spinner loading-sm" aria-hidden="true" /> : null}
                Crear grupo
              </button>
            </fieldset>
            {error ? <ApiErrorAlert error={error} /> : null}
            {status ? <StatusNote>{status}</StatusNote> : null}
          </div>
        </form>
      ) : (
        <PanelNote>Tu rol puede consultar los grupos, pero no crear nuevos.</PanelNote>
      )}

      <div className="card border border-base-300 bg-base-100">
        <div className="card-body gap-4">
          <h3 className="card-title text-lg">Grupos visibles</h3>
          {loading ? (
            <LoadingBlock label="Cargando grupos" />
          ) : groups.length === 0 ? (
            <div className="alert">
              <p>No hay grupos visibles para tu rol.</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="table">
                <caption className="sr-only">Grupos visibles para la sesión</caption>
                <thead>
                  <tr>
                    <th scope="col">Año</th>
                    <th scope="col">Grado</th>
                    <th scope="col">Sección</th>
                    <th scope="col">Materia</th>
                    <th scope="col">Grupo</th>
                    <th scope="col">ID</th>
                  </tr>
                </thead>
                <tbody>
                  {groups.map((group) => (
                    <tr key={group.id}>
                      <td>{group.school_year}</td>
                      <td>{group.grade}</td>
                      <td>{group.section}</td>
                      <td>{subjectName(group.subject_id)}</td>
                      <td className="whitespace-nowrap">{groupLabel(group)}</td>
                      <td>
                        <span className="font-mono text-xs break-all">{group.id}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
