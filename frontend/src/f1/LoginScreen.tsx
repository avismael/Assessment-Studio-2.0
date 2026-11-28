import { useState } from "react";
import type { FormEvent } from "react";

import { login } from "../api";
import type { Session } from "../api";
import { DEMO_TENANTS, MANUAL_TENANT, isInstitutionId, errorParts } from "../demo";
import type { ErrorParts } from "../demo";

export function LoginScreen({
  notice,
  onAuthenticated,
}: {
  notice: string | null;
  onAuthenticated: (session: Session) => void;
}) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [tenantChoice, setTenantChoice] = useState<string>(DEMO_TENANTS[0].id);
  const [manualTenant, setManualTenant] = useState("");
  const [error, setError] = useState<ErrorParts | null>(null);
  const [busy, setBusy] = useState(false);

  const manual = tenantChoice === MANUAL_TENANT;
  const tenantId = manual ? manualTenant.trim() : tenantChoice;

  function fail(message: string) {
    setError({ code: null, message });
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!email.trim()) return fail("Escribí el correo de la cuenta.");
    if (!password) return fail("Escribí la contraseña que imprimió el seed.");
    if (!isInstitutionId(tenantId)) {
      return fail("El UUID de la institución no es válido. Copiá el que imprimió el seed.");
    }

    setError(null);
    setBusy(true);
    try {
      const session = await login({ email: email.trim(), password, tenant_id: tenantId });
      onAuthenticated(session);
    } catch (caught) {
      setError(errorParts(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-8">
      <header className="max-w-3xl border-b border-base-300 pb-6">
        <span className="badge badge-outline">Vista previa F1 · datos sintéticos</span>
        <h1 className="mt-4 text-3xl font-bold tracking-tight sm:text-4xl">
          Entrar a la demo F1
        </h1>
        <p className="mt-3 max-w-prose leading-relaxed">
          La demo usa una sesión de personal real contra la API local, pero con cuentas e
          instituciones de ejemplo. Elegí una institución demo o pegá el UUID que imprime el
          seed.
        </p>
      </header>

      <div className="grid items-start gap-8 lg:grid-cols-[1fr_1.1fr]">
        <section aria-labelledby="login-steps" className="max-w-prose">
          <h2 id="login-steps" className="text-lg font-semibold">
            Cómo entrar
          </h2>
          <ol className="mt-4 list-decimal space-y-4 ps-6 marker:font-bold marker:text-primary">
            <li>
              <p className="font-medium">Elegí la institución</p>
              <p className="text-sm leading-relaxed text-base-content/70">
                Demo Norte o Demo Sur vienen del seed. Podés pegar otro UUID si la API usa una
                institución distinta.
              </p>
            </li>
            <li>
              <p className="font-medium">Usá una cuenta sintética</p>
              <p className="text-sm leading-relaxed text-base-content/70">
                Por ejemplo <span className="font-mono">admin@demo.test</span> para administración
                o <span className="font-mono">docente@demo.test</span> para docencia.
              </p>
            </li>
            <li>
              <p className="font-medium">Pegá la contraseña impresa</p>
              <p className="text-sm leading-relaxed text-base-content/70">
                El script <span className="font-mono">scripts/seed_demo.py</span> imprime una
                contraseña aleatoria. Esta vista no la guarda ni la escribe en el código.
              </p>
            </li>
          </ol>
          <div className="alert mt-6 text-sm">
            <p>
              La interfaz no usa localStorage ni sessionStorage para el token CSRF: si recargás la
              página, volvés a este formulario.
            </p>
          </div>
        </section>

        <form
          noValidate
          onSubmit={submit}
          className="card border border-base-300 bg-base-100"
          aria-labelledby="login-form-title"
        >
          <div className="card-body gap-5">
            <h2 id="login-form-title" className="card-title">
              Datos de acceso
            </h2>

            {notice ? (
              <div role="alert" className="alert alert-warning alert-soft">
                <p>{notice}</p>
              </div>
            ) : null}

            {error ? (
              <div role="alert" className="alert alert-error alert-soft">
                <div className="min-w-0">
                  {error.code ? (
                    <p className="font-mono text-xs font-semibold">{error.code}</p>
                  ) : null}
                  <p className="break-words">{error.message}</p>
                </div>
              </div>
            ) : null}

            <fieldset className="fieldset gap-4">
              <legend className="fieldset-legend">Acceso de personal</legend>

              <div>
                <label htmlFor="login-email" className="label">
                  Correo
                </label>
                <input
                  id="login-email"
                  type="email"
                  autoComplete="username"
                  spellCheck={false}
                  placeholder="admin@demo.test"
                  className="input min-h-11 w-full"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                />
              </div>

              <div>
                <label htmlFor="login-password" className="label">
                  Contraseña
                </label>
                <input
                  id="login-password"
                  type="password"
                  autoComplete="current-password"
                  className="input min-h-11 w-full"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                />
              </div>

              <div>
                <label htmlFor="login-tenant" className="label">
                  Institución
                </label>
                <select
                  id="login-tenant"
                  className="select min-h-11 w-full"
                  value={tenantChoice}
                  onChange={(event) => {
                    setTenantChoice(event.target.value);
                    setError(null);
                  }}
                >
                  {DEMO_TENANTS.map((tenant) => (
                    <option key={tenant.id} value={tenant.id}>
                      {tenant.label} · {tenant.slug}
                    </option>
                  ))}
                  <option value={MANUAL_TENANT}>Otra institución (UUID manual)</option>
                </select>
              </div>

              {manual ? (
                <div>
                  <label htmlFor="login-tenant-manual" className="label">
                    UUID de la institución
                  </label>
                  <input
                    id="login-tenant-manual"
                    type="text"
                    autoComplete="off"
                    spellCheck={false}
                    placeholder="00000000-0000-4000-8000-000000000000"
                    className="input min-h-11 w-full font-mono text-sm"
                    value={manualTenant}
                    onChange={(event) => setManualTenant(event.target.value)}
                    aria-describedby="login-tenant-manual-hint"
                  />
                  <p id="login-tenant-manual-hint" className="label">
                    Imita el formato UUID del seed; la API rechaza instituciones ajenas a la
                    sesión.
                  </p>
                </div>
              ) : null}

              <button
                type="submit"
                className="btn btn-primary mt-2 min-h-11 w-full motion-reduce:transition-none"
                disabled={busy}
              >
                {busy ? <span className="loading loading-spinner loading-sm" aria-hidden="true" /> : null}
                Entrar
              </button>
            </fieldset>
          </div>
        </form>
      </div>
    </div>
  );
}
