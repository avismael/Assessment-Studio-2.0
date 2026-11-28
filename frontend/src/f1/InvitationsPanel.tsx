import { useCallback, useEffect, useId, useRef, useState } from "react";
import type { FormEvent } from "react";

import { createInvitation, listInvitations } from "../api";
import type { CreatedInvitation, Invitation, InvitationRole } from "../api";
import {
  errorParts,
  formatInvitationDate,
  INVITABLE_ROLES,
  invitationStatus,
  roleLabel,
} from "../demo";
import type { ErrorParts } from "../demo";
import { ApiErrorAlert, LoadingBlock, PanelNote } from "./shared";

export function InvitationsPanel({ tenantId }: { tenantId: string }) {
  const [invitations, setInvitations] = useState<Invitation[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [revision, setRevision] = useState(0);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<InvitationRole>("teacher");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ErrorParts | null>(null);
  const [created, setCreated] = useState<CreatedInvitation | null>(null);
  const [copyStatus, setCopyStatus] = useState<string | null>(null);
  const acceptLinkId = useId();
  const createdRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    listInvitations(tenantId).then(
      (next) => {
        if (!active) return;
        setInvitations(next);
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
  }, [tenantId, revision]);

  useEffect(() => {
    if (created) createdRef.current?.focus();
  }, [created]);

  const reload = useCallback(() => {
    setLoading(true);
    setRevision((current) => current + 1);
  }, []);

  const acceptLink = created
    ? `${window.location.origin}/app/accept#token=${encodeURIComponent(created.token)}`
    : "";

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setCopyStatus(null);
    const cleanEmail = email.trim();
    if (!cleanEmail) {
      setError({ code: null, message: "Escribí el correo de la persona." });
      return;
    }
    if (!cleanEmail.includes("@")) {
      setError({ code: null, message: "El correo no parece válido." });
      return;
    }

    setBusy(true);
    try {
      const result = await createInvitation(tenantId, { email: cleanEmail, role });
      setCreated(result);
      setEmail("");
      setRevision((current) => current + 1);
    } catch (caught) {
      setError(errorParts(caught));
    } finally {
      setBusy(false);
    }
  }

  async function copyLink() {
    if (!acceptLink) return;
    try {
      await navigator.clipboard.writeText(acceptLink);
      setCopyStatus("Enlace copiado al portapapeles.");
    } catch {
      setCopyStatus("No se pudo copiar automáticamente. Seleccioná el enlace y copialo.");
    }
  }

  return (
    <section aria-labelledby="invitations-title" className="space-y-6">
      <div>
        <h2 id="invitations-title" className="text-2xl font-bold tracking-tight">
          Invitaciones
        </h2>
        <p className="mt-2 max-w-prose text-sm leading-relaxed text-base-content/70">
          Sumá personal a esta institución con un enlace de un solo uso. El enlace vence a los
          siete días y el rol de administración no se puede invitar por API.
        </p>
      </div>

      <PanelNote>
        Solo administración puede crear invitaciones. Los roles disponibles son Docente,
        Dirección, Supervisión, Comité y Curador.
      </PanelNote>

      <form onSubmit={submit} className="card border border-base-300 bg-base-100">
        <div className="card-body gap-4">
          <h3 className="card-title text-lg">Nueva invitación</h3>
          <fieldset className="fieldset gap-4">
            <legend className="fieldset-legend">Datos de la invitación</legend>

            <div>
              <label htmlFor="invitation-email" className="label">
                Correo
              </label>
              <input
                id="invitation-email"
                type="email"
                autoComplete="off"
                spellCheck={false}
                placeholder="persona@institucion.test"
                className="input min-h-11 w-full"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                aria-describedby="invitation-email-hint"
              />
              <p id="invitation-email-hint" className="label">
                La API normaliza el correo y crea la membresía solo en esta institución.
              </p>
            </div>

            <div>
              <label htmlFor="invitation-role" className="label">
                Rol
              </label>
              <select
                id="invitation-role"
                className="select min-h-11 w-full"
                value={role}
                onChange={(event) => setRole(event.target.value as InvitationRole)}
              >
                {INVITABLE_ROLES.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>

            <button
              type="submit"
              className="btn btn-primary min-h-11 w-full motion-reduce:transition-none sm:w-auto"
              disabled={busy}
            >
              {busy ? <span className="loading loading-spinner loading-sm" aria-hidden="true" /> : null}
              Crear invitación
            </button>
          </fieldset>

          {error ? <ApiErrorAlert error={error} /> : null}

          {created ? (
            <div
              ref={createdRef}
              role="status"
              tabIndex={-1}
              className="alert alert-success alert-soft items-start"
            >
              <div className="min-w-0 space-y-4">
                <div>
                  <p className="font-semibold">
                    Invitación creada para <span className="break-all">{created.email}</span>.
                  </p>
                  <p className="text-sm">
                    Este token no se volverá a mostrar. Compartí el enlace por un canal acordado.
                  </p>
                </div>

                <div>
                  <p className="label">Token de un solo uso</p>
                  <pre className="overflow-x-auto rounded-box bg-base-200 p-3 text-sm">
                    <code className="break-all">{created.token}</code>
                  </pre>
                </div>

                <div>
                  <label htmlFor={acceptLinkId} className="label">
                    Enlace de aceptación
                  </label>
                  <input
                    id={acceptLinkId}
                    readOnly
                    value={acceptLink}
                    className="input min-h-11 w-full font-mono text-sm"
                  />
                </div>

                <div className="flex flex-wrap items-center gap-3">
                  <button
                    type="button"
                    onClick={() => void copyLink()}
                    className="btn btn-sm min-h-11 motion-reduce:transition-none"
                  >
                    Copiar enlace
                  </button>
                  {copyStatus ? <p className="text-sm">{copyStatus}</p> : null}
                </div>

                <p className="text-xs text-base-content/70">
                  El token viaja en el fragmento de la URL (<span className="font-mono">#token=…</span>)
                  y no se envía al servidor al abrir el enlace.
                </p>
              </div>
            </div>
          ) : null}
        </div>
      </form>

      <div className="card border border-base-300 bg-base-100">
        <div className="card-body gap-4">
          <h3 className="card-title text-lg">Invitaciones de la institución</h3>
          {loading ? (
            <LoadingBlock label="Cargando invitaciones" />
          ) : loadError ? (
            <ApiErrorAlert error={loadError} onRetry={reload} />
          ) : invitations.length === 0 ? (
            <div className="alert">
              <p>Todavía no hay invitaciones en esta institución.</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="table">
                <caption className="sr-only">Invitaciones de la institución</caption>
                <thead>
                  <tr>
                    <th scope="col">Correo</th>
                    <th scope="col">Rol</th>
                    <th scope="col">Estado</th>
                    <th scope="col">Creada</th>
                    <th scope="col">Vence</th>
                    <th scope="col">Aceptada</th>
                  </tr>
                </thead>
                <tbody>
                  {invitations.map((invitation) => {
                    const status = invitationStatus(invitation);
                    return (
                      <tr key={invitation.id}>
                        <td className="break-all">{invitation.email}</td>
                        <td>{roleLabel(invitation.role)}</td>
                        <td>
                          <span className={`badge ${status.badge}`}>{status.label}</span>
                        </td>
                        <td>{formatInvitationDate(invitation.created_at)}</td>
                        <td>{formatInvitationDate(invitation.expires_at)}</td>
                        <td>
                          {invitation.accepted_at
                            ? formatInvitationDate(invitation.accepted_at)
                            : "—"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          <p className="text-xs text-base-content/60">
            La lista nunca muestra tokens. El token de una invitación se entrega una sola vez al
            crearla.
          </p>
        </div>
      </div>
    </section>
  );
}
