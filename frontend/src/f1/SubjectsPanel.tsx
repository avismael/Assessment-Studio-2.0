/**
 * Subjects panel: institution metadata.
 *
 * Only administration creates subjects (`MANAGE_SUBJECTS = {admin}` on the
 * server); everyone else sees the catalogue and a note explaining who to ask.
 */

import { useId, useState } from "react";
import type { FormEvent } from "react";

import { createSubject } from "../api";
import type { Subject } from "../api";
import { ApiErrorAlert } from "./shared";

export function SubjectsPanel({
  tenantId,
  subjects,
  loading,
  canManage,
  onCreated,
}: {
  tenantId: string;
  subjects: Subject[];
  loading: boolean;
  canManage: boolean;
  onCreated: (subject: Subject) => void;
}) {
  const id = useId();
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const created = await createSubject(tenantId, {
        code: code.trim().toUpperCase(),
        name: name.trim(),
      });
      onCreated(created);
      setCode("");
      setName("");
      setNotice(`Materia creada: ${created.name} (${created.code}).`);
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <section className="space-y-2">
        <h2 className="text-2xl font-bold tracking-tight">Materias</h2>
        <p className="max-w-prose leading-relaxed text-base-content/80">
          La materia es el catálogo de la institución: agrupa los grupos, el currículo y el banco
          de preguntas. {canManage
            ? "Como administración, podés crear materias nuevas."
            : "Solo administración puede crear materias; pedile a esa cuenta que agregue la que necesitás."}
        </p>
      </section>

      {canManage ? (
        <section
          aria-labelledby={`${id}-title`}
          className="card border border-base-300 bg-base-100"
        >
          <form className="card-body gap-4" noValidate onSubmit={handleSubmit}>
            <h3 id={`${id}-title`} className="card-title text-lg">
              Nueva materia
            </h3>
            <div className="grid gap-4 sm:grid-cols-[10rem_minmax(0,1fr)]">
              <div>
                <label htmlFor={`${id}-code`} className="label">
                  Código
                </label>
                <input
                  id={`${id}-code`}
                  className="input min-h-11 w-full font-mono uppercase"
                  value={code}
                  maxLength={16}
                  required
                  autoComplete="off"
                  placeholder="MATH"
                  onChange={(event) => setCode(event.target.value)}
                />
                <p className="label">Hasta 16 caracteres; se guarda en mayúsculas.</p>
              </div>
              <div>
                <label htmlFor={`${id}-name`} className="label">
                  Nombre
                </label>
                <input
                  id={`${id}-name`}
                  className="input min-h-11 w-full"
                  value={name}
                  maxLength={80}
                  required
                  autoComplete="off"
                  placeholder="Matemática"
                  onChange={(event) => setName(event.target.value)}
                />
                <p className="label">Es el nombre que verán docentes y estudiantes.</p>
              </div>
            </div>
            {error ? <ApiErrorAlert error={error} /> : null}
            <div>
              <button
                type="submit"
                disabled={busy || code.trim() === "" || name.trim() === ""}
                className="btn btn-primary min-h-11 motion-reduce:transition-none"
              >
                {busy ? (
                  <span className="loading loading-spinner loading-sm" aria-hidden="true" />
                ) : null}
                Crear materia
              </button>
            </div>
            <p role="status" aria-live="polite" className="text-sm">
              {notice ?? ""}
            </p>
          </form>
        </section>
      ) : (
        <div className="alert alert-info alert-soft">
          <p>
            Tu rol puede consultar materias pero no crearlas. Si falta una, pedile a
            administración que la agregue antes de crear el grupo.
          </p>
        </div>
      )}

      <section aria-labelledby={`${id}-list`} className="card border border-base-300 bg-base-100">
        <div className="card-body gap-4">
          <h3 id={`${id}-list`} className="card-title text-lg">
            Materias de la institución
          </h3>
          {loading ? (
            <p aria-busy="true">Cargando materias…</p>
          ) : subjects.length === 0 ? (
            <p className="text-base-content/80">
              Todavía no hay materias. {canManage
                ? "Creá la primera con el formulario de arriba."
                : "Administración debe crear la primera."}
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="table">
                <caption className="sr-only">Materias de la institución</caption>
                <thead>
                  <tr>
                    <th scope="col">Código</th>
                    <th scope="col">Nombre</th>
                    <th scope="col">Identificador</th>
                  </tr>
                </thead>
                <tbody>
                  {subjects.map((subject) => (
                    <tr key={subject.id}>
                      <td className="font-mono">{subject.code}</td>
                      <td>{subject.name}</td>
                      <td className="font-mono text-xs text-base-content/70">{subject.id}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
