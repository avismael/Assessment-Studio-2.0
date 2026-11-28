import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link, useNavigate } from "react-router";

import { acceptInvitation, login } from "../api";
import type { AcceptedInvitation, Session } from "../api";
import { errorParts, tenantLabel, SYNTHETIC_WARNING } from "../demo";
import type { ErrorParts } from "../demo";
import { ApiErrorAlert } from "./shared";

function readTokenFromHash(): string {
  if (typeof window === "undefined") return "";
  const hash = window.location.hash;
  if (!hash) return "";
  const params = new URLSearchParams(hash.startsWith("#") ? hash.slice(1) : hash);
  return (params.get("token") ?? "").trim();
}

export function AcceptInvitation({
  onAuthenticated,
}: {
  onAuthenticated: (session: Session) => void;
}) {
  const navigate = useNavigate();
  const [token] = useState(readTokenFromHash);
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ErrorParts | null>(null);
  const [accepted, setAccepted] = useState<AcceptedInvitation | null>(null);
  const [autoLoginError, setAutoLoginError] = useState<ErrorParts | null>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    headingRef.current?.focus();
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setAutoLoginError(null);

    if (password.length < 12) {
      setError({ code: null, message: "La contraseña debe tener al menos 12 caracteres." });
      return;
    }
    if (password !== confirmation) {
      setError({ code: null, message: "La contraseña y la confirmación no coinciden." });
      return;
    }

    setBusy(true);
    try {
      const result = await acceptInvitation({ token, password });
      window.history.replaceState(null, "", "/app/accept");
      try {
        const session = await login({
          email: result.email,
          password,
          tenant_id: result.tenant_id,
        });
        onAuthenticated(session);
        navigate("/app", { replace: true });
      } catch (caught) {
        setAccepted(result);
        setAutoLoginError(errorParts(caught));
      }
    } catch (caught) {
      setError(errorParts(caught));
    } finally {
      setPassword("");
      setConfirmation("");
      setBusy(false);
    }
  }

  if (!token) {
    return (
      <section aria-labelledby="accept-title" className="max-w-2xl space-y-6">
        <header>
          <span className="badge badge-outline">Vista previa F1 · datos sintéticos</span>
          <h1
            id="accept-title"
            ref={headingRef}
            tabIndex={-1}
            className="mt-4 text-3xl font-bold tracking-tight sm:text-4xl"
          >
            Aceptar invitación
          </h1>
        </header>
        <div className="alert alert-warning alert-soft">
          <p>{SYNTHETIC_WARNING}</p>
        </div>
        <div role="alert" className="alert alert-error alert-soft">
          <p>El enlace no incluye un token de invitación. Pedí un enlace nuevo a administración.</p>
        </div>
        <Link to="/app" className="btn btn-primary min-h-11 motion-reduce:transition-none">
          Ir al inicio de sesión
        </Link>
      </section>
    );
  }

  if (accepted) {
    return (
      <section aria-labelledby="accept-title" className="max-w-2xl space-y-6">
        <header>
          <span className="badge badge-outline">Vista previa F1 · datos sintéticos</span>
          <h1
            id="accept-title"
            ref={headingRef}
            tabIndex={-1}
            className="mt-4 text-3xl font-bold tracking-tight sm:text-4xl"
          >
            Aceptar invitación
          </h1>
        </header>
        <div role="status" className="alert alert-success alert-soft">
          <p>
            Invitación aceptada para <span className="break-all">{accepted.email}</span> en{" "}
            {tenantLabel(accepted.tenant_id)}.
          </p>
        </div>
        {autoLoginError ? (
          <div role="alert" className="alert alert-warning alert-soft">
            <div className="min-w-0">
              <p>La cuenta quedó creada, pero no se pudo iniciar sesión automáticamente.</p>
              {autoLoginError.code ? (
                <p className="font-mono text-xs font-semibold">{autoLoginError.code}</p>
              ) : null}
              <p className="break-words">{autoLoginError.message}</p>
            </div>
          </div>
        ) : null}
        <p className="max-w-prose text-sm leading-relaxed">
          Ingresá con tu correo y la contraseña que acabas de definir.
        </p>
        <Link to="/app" className="btn btn-primary min-h-11 motion-reduce:transition-none">
          Ir al inicio de sesión
        </Link>
      </section>
    );
  }

  return (
    <section aria-labelledby="accept-title" className="max-w-2xl space-y-6">
      <header>
        <span className="badge badge-outline">Vista previa F1 · datos sintéticos</span>
        <h1
          id="accept-title"
          ref={headingRef}
          tabIndex={-1}
          className="mt-4 text-3xl font-bold tracking-tight sm:text-4xl"
        >
          Aceptar invitación
        </h1>
        <p className="mt-3 max-w-prose leading-relaxed">
          Definí la contraseña de tu cuenta de personal. La invitación es de un solo uso y vence a
          los siete días.
        </p>
      </header>

      <div className="alert alert-warning alert-soft">
        <p>{SYNTHETIC_WARNING}</p>
      </div>

      <form noValidate onSubmit={submit} className="card border border-base-300 bg-base-100">
        <div className="card-body gap-5">
          <h2 className="card-title">Crear contraseña</h2>
          <fieldset className="fieldset gap-4">
            <legend className="fieldset-legend">Datos de la cuenta</legend>

            <div>
              <label htmlFor="accept-password" className="label">
                Contraseña
              </label>
              <input
                id="accept-password"
                type="password"
                autoComplete="new-password"
                className="input min-h-11 w-full"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                aria-describedby="accept-password-hint"
              />
              <p id="accept-password-hint" className="label">
                Mínimo 12 caracteres.
              </p>
            </div>

            <div>
              <label htmlFor="accept-confirmation" className="label">
                Confirmar contraseña
              </label>
              <input
                id="accept-confirmation"
                type="password"
                autoComplete="new-password"
                className="input min-h-11 w-full"
                value={confirmation}
                onChange={(event) => setConfirmation(event.target.value)}
              />
            </div>

            <button
              type="submit"
              className="btn btn-primary mt-2 min-h-11 w-full motion-reduce:transition-none"
              disabled={busy}
            >
              {busy ? <span className="loading loading-spinner loading-sm" aria-hidden="true" /> : null}
              Aceptar invitación
            </button>
          </fieldset>

          {error ? <ApiErrorAlert error={error} /> : null}
        </div>
      </form>

      <p className="text-xs text-base-content/60">
        El token se lee del fragmento de la URL y no se guarda en localStorage, sessionStorage ni
        IndexedDB. La contraseña tampoco se guarda.
      </p>
    </section>
  );
}
