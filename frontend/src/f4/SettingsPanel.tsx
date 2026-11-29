/**
 * F4 tenant AI settings tab (administration only).
 *
 * Reads and writes `GET|PUT /tenants/{tid}/ai/settings`. The screen shows the
 * tenant preference next to the deployment default and the resolved values, so
 * an administrator can tell where the effective provider and quota come from.
 *
 * The form never asks for, sends or stores an API key: a real provider with
 * credentials is an operator/backend step, and this contract only carries
 * `provider` and `daily_job_quota`. Disabling AI never blocks taking,
 * submitting or grading an exam; the manual path always exists.
 */

import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import { ApiError } from "../api";
import { describeAiError, getAiSettings, updateAiSettings } from "./client";
import type { AiErrorParts, AiSettings, AiSettingsProvider } from "./client";
import {
  AiAlert,
  AiAlertParts,
  FormCard,
  LoadingBlock,
  Note,
  SectionHeading,
  StatusLine,
} from "./shared";

const PROVIDER_LABELS: Record<string, string> = {
  inherit: "Heredar del entorno",
  disabled: "Deshabilitado",
  synthetic: "Sintético (sin red)",
};

function providerLabel(value: string): string {
  return PROVIDER_LABELS[value] ?? value;
}

/** The tenant value is `inherit`; an explicit choice comes from the institution. */
function providerOrigin(provider: AiSettingsProvider): string {
  return provider === "inherit" ? "Entorno del despliegue" : "Institución";
}

type QuotaMode = "inherit" | "custom";

interface FormState {
  provider: AiSettingsProvider;
  quotaMode: QuotaMode;
  customQuota: string;
}

function formFrom(settings: AiSettings): FormState {
  return {
    provider: settings.provider,
    quotaMode: settings.daily_job_quota === null ? "inherit" : "custom",
    customQuota: settings.daily_job_quota === null ? "" : String(settings.daily_job_quota),
  };
}

/** A 403/422 from this endpoint needs a message about settings, not about questions. */
function settingsErrorParts(error: unknown): AiErrorParts {
  if (error instanceof ApiError) {
    if (error.status === 403) {
      return {
        code: error.code || "permission_denied",
        message: "Solo la administración puede cambiar la configuración de IA de la institución.",
      };
    }
    if (error.status === 422) {
      return {
        code: error.code || "invalid_request",
        message:
          "El servidor rechazó la configuración: el cupo diario debe ser un número entero entre 0 y 10000.",
      };
    }
  }
  return describeAiError(error);
}

export function SettingsPanel({ tenantId }: { tenantId: string }) {
  const [settings, setSettings] = useState<AiSettings | null>(null);
  const [load, setLoad] = useState<"loading" | "ready" | "error">("loading");
  const [loadError, setLoadError] = useState<unknown>(null);
  const [attempt, setAttempt] = useState(0);

  const [provider, setProvider] = useState<AiSettingsProvider>("inherit");
  const [quotaMode, setQuotaMode] = useState<QuotaMode>("inherit");
  const [customQuota, setCustomQuota] = useState("");

  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<AiErrorParts | null>(null);
  const [localError, setLocalError] = useState<string | null>(null);
  const [refreshError, setRefreshError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  function applySettings(next: AiSettings) {
    setSettings(next);
    const form = formFrom(next);
    setProvider(form.provider);
    setQuotaMode(form.quotaMode);
    setCustomQuota(form.customQuota);
  }

  useEffect(() => {
    let active = true;
    getAiSettings(tenantId).then(
      (next) => {
        if (!active) return;
        applySettings(next);
        setLoadError(null);
        setLoad("ready");
      },
      (caught: unknown) => {
        if (!active) return;
        setLoadError(caught);
        setLoad("error");
      },
    );
    return () => {
      active = false;
    };
  }, [tenantId, attempt]);

  async function save() {
    setLocalError(null);
    setSaveError(null);
    setRefreshError(null);
    setNotice(null);

    let quota: number | null = null;
    if (quotaMode === "custom") {
      const text = customQuota.trim();
      if (!/^\d+$/.test(text)) {
        setLocalError("Escribí el cupo diario como un número entero entre 0 y 10000.");
        return;
      }
      quota = Number(text);
    }

    setSaving(true);
    try {
      const saved = await updateAiSettings(tenantId, { provider, daily_job_quota: quota });
      setSettings(saved);
      setNotice("Configuración guardada. El servidor confirmó el cambio.");
      try {
        const refreshed = await getAiSettings(tenantId);
        applySettings(refreshed);
      } catch (caught) {
        const parts = settingsErrorParts(caught);
        setRefreshError(
          `La configuración se guardó, pero no se pudo refrescar el estado del servidor. ${parts.message}`,
        );
      }
    } catch (caught) {
      setSaveError(settingsErrorParts(caught));
    } finally {
      setSaving(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void save();
  }

  return (
    <section aria-labelledby="ai-settings-title" className="space-y-6">
      <SectionHeading id="ai-settings-title" title="Configuración de la IA">
        Solo la administración ve y cambia estas preferencias. La institución puede heredar el
        valor del despliegue o fijar el suyo; el servidor resuelve siempre el valor efectivo.
      </SectionHeading>

      {load === "error" ? (
        <AiAlert
          error={loadError}
          onRetry={() => {
            setLoad("loading");
            setAttempt((current) => current + 1);
          }}
        />
      ) : null}
      {load === "loading" ? <LoadingBlock label="Leyendo la configuración de IA" /> : null}

      {load === "ready" && settings ? (
        <>
          <div className="rounded-box border border-base-300 bg-base-100 p-4">
            <div className="grid gap-2 text-sm leading-relaxed sm:grid-cols-2">
              <p>
                <span className="font-medium">Proveedor efectivo:</span>{" "}
                {providerLabel(settings.effective_provider)}
              </p>
              <p>
                <span className="font-medium">Origen del proveedor:</span>{" "}
                {providerOrigin(settings.provider)}
              </p>
              <p>
                <span className="font-medium">Valor predeterminado del despliegue:</span>{" "}
                {providerLabel(settings.deployment_provider)}
              </p>
              <p>
                <span className="font-medium">Tiempo máximo por trabajo:</span>{" "}
                {settings.timeout_seconds} segundos
              </p>
              <p>
                <span className="font-medium">Uso de hoy:</span> {settings.used_today} de{" "}
                {settings.effective_quota} trabajos
              </p>
              <p>
                <span className="font-medium">Cupo predeterminado del despliegue:</span>{" "}
                {settings.deployment_quota} trabajos por día
              </p>
            </div>
            {settings.limit_reached ? (
              <div role="status" className="alert alert-warning alert-soft mt-4">
                <p>
                  <strong>Límite diario alcanzado.</strong> La institución no puede iniciar más
                  trabajos de IA hoy; el camino manual sigue disponible.
                </p>
              </div>
            ) : null}
          </div>

          <form onSubmit={submit} noValidate className="space-y-6">
            <FormCard title="Proveedor de IA">
              <div>
                <label htmlFor="ai-settings-provider" className="label">
                  Proveedor de IA
                </label>
                <select
                  id="ai-settings-provider"
                  className="select min-h-11 w-full"
                  value={provider}
                  onChange={(event) =>
                    setProvider(event.target.value as AiSettingsProvider)
                  }
                  aria-describedby="ai-settings-provider-hint"
                >
                  <option value="inherit">Heredar del entorno</option>
                  <option value="disabled">Deshabilitado</option>
                  <option value="synthetic">Sintético (sin red)</option>
                </select>
                <p
                  id="ai-settings-provider-hint"
                  className="label whitespace-normal text-sm leading-relaxed"
                >
                  «Heredar del entorno» usa el proveedor configurado en el despliegue.
                </p>
              </div>

              <Note tone="info">
                <p>
                  Un proveedor real con credenciales es un paso de operación en el backend. Esta
                  pantalla nunca pide ni guarda claves de API: no hay campos para claves, tokens ni
                  secretos, y la base de datos no los almacena.
                </p>
              </Note>
            </FormCard>

            <FormCard title="Cupo diario de trabajos de IA">
              <fieldset>
                <legend className="label mb-2">Origen del cupo</legend>
                <div className="space-y-2">
                  <label className="label cursor-pointer justify-start gap-3">
                    <input
                      type="radio"
                      name="ai-quota-mode"
                      className="radio"
                      value="inherit"
                      checked={quotaMode === "inherit"}
                      onChange={() => setQuotaMode("inherit")}
                    />
                    <span>Heredar del entorno</span>
                  </label>
                  <label className="label cursor-pointer justify-start gap-3">
                    <input
                      type="radio"
                      name="ai-quota-mode"
                      className="radio"
                      value="custom"
                      checked={quotaMode === "custom"}
                      onChange={() => setQuotaMode("custom")}
                    />
                    <span>Usar un cupo propio</span>
                  </label>
                </div>

                <div className="mt-4 max-w-xs">
                  <label htmlFor="ai-settings-quota" className="label">
                    Cupo diario propio
                  </label>
                  <input
                    id="ai-settings-quota"
                    type="number"
                    min={0}
                    max={10000}
                    step={1}
                    inputMode="numeric"
                    className="input min-h-11 w-full"
                    value={customQuota}
                    disabled={quotaMode !== "custom"}
                    onChange={(event) => setCustomQuota(event.target.value)}
                    aria-describedby="ai-settings-quota-hint"
                  />
                  <p
                    id="ai-settings-quota-hint"
                    className="label whitespace-normal text-sm leading-relaxed"
                  >
                    Entre 0 y 10000 trabajos por día. Un cupo de 0 bloquea todos los trabajos de IA
                    de la institución.
                  </p>
                </div>
              </fieldset>

              <Note tone="warning">
                <p>
                  Deshabilitar la IA no impide rendir, entregar ni calificar un examen. El camino
                  manual siempre está disponible.
                </p>
              </Note>
            </FormCard>

            {localError ? (
              <div role="alert" className="alert alert-error alert-soft">
                <p>{localError}</p>
              </div>
            ) : null}
            {saveError ? <AiAlertParts parts={saveError} /> : null}
            {refreshError ? <Note tone="warning">{refreshError}</Note> : null}
            {notice ? <StatusLine>{notice}</StatusLine> : null}

            <div className="flex flex-wrap gap-3">
              <button
                type="submit"
                className="btn btn-primary min-h-11 motion-reduce:transition-none"
                disabled={saving}
              >
                {saving ? (
                  <span className="loading loading-spinner loading-sm" aria-hidden="true" />
                ) : null}
                Guardar configuración
              </button>
            </div>
          </form>
        </>
      ) : null}
    </section>
  );
}
