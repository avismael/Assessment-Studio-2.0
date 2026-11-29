/**
 * Student access form.
 *
 * `access` collects the four values the teacher hands out. `pin` is the
 * re-entry form shown after the 30-minute access session expires; it keeps the
 * institution, assignment code and NIE in memory only.
 */

import { useId, useState } from "react";
import type { FormEvent } from "react";

import { SYNTHETIC_WARNING } from "../../demo";

export interface AccessValues {
  tenantSlug: string;
  assignmentCode: string;
  nie: string;
  pin: string;
}

interface RetainedValues {
  tenantSlug: string;
  assignmentCode: string;
  nie: string;
}

interface AccessFormProps {
  mode: "access" | "pin";
  retained: RetainedValues | null;
  busy: boolean;
  error: string | null;
  onSubmit: (values: AccessValues) => void;
}

export function AccessForm({ mode, retained, busy, error, onSubmit }: AccessFormProps) {
  const fieldId = useId();
  const [tenantSlug, setTenantSlug] = useState(retained?.tenantSlug ?? "");
  const [assignmentCode, setAssignmentCode] = useState(retained?.assignmentCode ?? "");
  const [nie, setNie] = useState(retained?.nie ?? "");
  const [pin, setPin] = useState("");

  const pinOnly = mode === "pin" && retained !== null;

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onSubmit({
      tenantSlug: pinOnly ? (retained?.tenantSlug ?? "") : tenantSlug,
      assignmentCode: pinOnly ? (retained?.assignmentCode ?? "") : assignmentCode,
      nie: pinOnly ? (retained?.nie ?? "") : nie,
      pin,
    });
  }

  return (
    <section className="mx-auto max-w-xl">
      <form onSubmit={handleSubmit} className="card border border-base-300 bg-base-100">
        <div className="card-body gap-5">
          <div>
            <p className="badge badge-outline">Acceso del estudiante</p>
            <h1 className="mt-3 text-3xl font-bold tracking-tight">
              {pinOnly ? "Reanudar tu acceso" : "Ingresar a la evaluación"}
            </h1>
          </div>
          <div className="alert alert-warning alert-soft text-sm">
            <p>{SYNTHETIC_WARNING}</p>
          </div>
          <p className="max-w-prose leading-relaxed">
            {pinOnly
              ? "Tu sesión de acceso venció. Ingresá tu PIN para continuar el mismo intento; las respuestas guardadas se conservan."
              : "Usá los cuatro datos que te entregó tu docente. Tus respuestas se guardan en este dispositivo mientras respondés."}
          </p>

          {pinOnly && retained ? (
            <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 rounded-field bg-base-200 p-3 text-sm">
              <dt className="font-semibold">Institución</dt>
              <dd className="break-words">{retained.tenantSlug}</dd>
              <dt className="font-semibold">Evaluación</dt>
              <dd className="break-words">{retained.assignmentCode}</dd>
              <dt className="font-semibold">NIE</dt>
              <dd className="break-words">{retained.nie}</dd>
            </dl>
          ) : null}

          {error ? (
            <div role="alert" className="alert alert-error alert-soft">
              <p>{error}</p>
            </div>
          ) : null}

          <div className="space-y-4">
            {pinOnly ? null : (
              <>
                <div className="space-y-1">
                  <label htmlFor={`${fieldId}-tenant`} className="label">
                    Institución (identificador)
                  </label>
                  <input
                    id={`${fieldId}-tenant`}
                    type="text"
                    className="input w-full"
                    value={tenantSlug}
                    required
                    autoComplete="off"
                    autoCapitalize="none"
                    spellCheck={false}
                    aria-describedby={`${fieldId}-tenant-help`}
                    onChange={(event) => setTenantSlug(event.target.value)}
                  />
                  <p id={`${fieldId}-tenant-help`} className="text-sm leading-relaxed">
                    Es el identificador corto de tu institución, por ejemplo demo-north.
                  </p>
                </div>
                <div className="space-y-1">
                  <label htmlFor={`${fieldId}-code`} className="label">
                    Código de la evaluación
                  </label>
                  <input
                    id={`${fieldId}-code`}
                    type="text"
                    className="input w-full"
                    value={assignmentCode}
                    required
                    autoComplete="off"
                    autoCapitalize="characters"
                    spellCheck={false}
                    onChange={(event) => setAssignmentCode(event.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor={`${fieldId}-nie`} className="label">
                    NIE
                  </label>
                  <input
                    id={`${fieldId}-nie`}
                    type="text"
                    className="input w-full"
                    value={nie}
                    required
                    autoComplete="off"
                    autoCapitalize="none"
                    spellCheck={false}
                    aria-describedby={`${fieldId}-nie-help`}
                    onChange={(event) => setNie(event.target.value)}
                  />
                  <p id={`${fieldId}-nie-help`} className="text-sm leading-relaxed">
                    Es el número de expediente que te entregó tu docente. El NIE no es secreto.
                  </p>
                </div>
              </>
            )}
            <div className="space-y-1">
              <label htmlFor={`${fieldId}-pin`} className="label">
                PIN de acceso
              </label>
              <input
                id={`${fieldId}-pin`}
                type="password"
                className="input w-full"
                value={pin}
                required
                autoFocus={pinOnly}
                autoComplete="off"
                spellCheck={false}
                aria-describedby={`${fieldId}-pin-help`}
                onChange={(event) => setPin(event.target.value)}
              />
              <p id={`${fieldId}-pin-help`} className="text-sm leading-relaxed">
                El PIN es personal: no lo compartas. Si no lo tenés, pedíselo a tu docente.
              </p>
            </div>
          </div>

          <button type="submit" className="btn btn-primary min-h-11" disabled={busy}>
            {busy ? "Verificando…" : pinOnly ? "Reanudar con mi PIN" : "Entrar"}
          </button>

          <p className="border-t border-base-300 pt-4 text-sm leading-relaxed">
            Tu docente entrega estos datos. La sesión de acceso dura 30 minutos y el servidor
            controla el tiempo de la evaluación.
          </p>
        </div>
      </form>
    </section>
  );
}
