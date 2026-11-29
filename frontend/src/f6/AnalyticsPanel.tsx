/**
 * F6 analytics panel: official-attempt policy, sample counts, per-item
 * indicators, distractor bars and the guarded reliability block.
 *
 * Every indicator without a valid denominator renders «No calculable» with the
 * API's machine-readable reason. The panel never prints a number the server did
 * not compute, and it states that alpha is not proof of validity.
 */

import type { PanelRow } from "../f2/teacher/client";
import {
  POLICY_LABELS,
  OFFICIAL_POLICIES,
  formatDateTime,
  formatRate,
  itemFlagLabel,
  questionTypeLabel,
} from "./client";
import type { AnalyticsItem, AnalyticsView, OfficialPolicy, Reliability } from "./client";
import {
  EmptyState,
  F6Alert,
  IndicatorValue,
  LoadingBlock,
  Note,
  Panel,
  SectionHeading,
} from "./shared";

/** A, B, C… in the declared option order; the API sends ids, not letters. */
function optionLetter(index: number): string {
  return index < 26 ? String.fromCharCode(65 + index) : String(index + 1);
}

interface AnalyticsPanelProps {
  analytics: AnalyticsView | null;
  loading: boolean;
  error: unknown;
  policy: OfficialPolicy;
  onPolicyChange: (policy: OfficialPolicy) => void;
  attemptId: string;
  onAttemptChange: (attemptId: string) => void;
  attempts: PanelRow[];
  attemptsLoading: boolean;
  needsAttempt: boolean;
  onReload: () => void;
}

function Counts({ view }: { view: AnalyticsView }) {
  return (
    <div className="stats stats-vertical border border-base-300 bg-base-100 sm:stats-horizontal">
      <div className="stat" role="group" aria-label="Intentos elegibles (n)">
        <div className="stat-title">Intentos elegibles (n)</div>
        <div className="stat-value text-2xl">{view.n.eligible}</div>
      </div>
      <div className="stat" role="group" aria-label="Intentos respondidos">
        <div className="stat-title">Respondidos</div>
        <div className="stat-value text-2xl">{view.n.answered}</div>
      </div>
      <div className="stat" role="group" aria-label="Intentos faltantes">
        <div className="stat-title">Faltantes</div>
        <div className="stat-value text-2xl">{view.n.missing}</div>
      </div>
    </div>
  );
}

function ItemRow({ item }: { item: AnalyticsItem }) {
  return (
    <tr>
      <th scope="row" className="whitespace-nowrap">
        {item.position + 1}
      </th>
      <td className="whitespace-nowrap">{questionTypeLabel(item.type)}</td>
      <td className="whitespace-nowrap">{item.max_points}</td>
      <td>
        <RateCell value={item.correct_rate} reason={item.reason} />
      </td>
      <td>
        <RateCell value={item.partial_rate} reason={item.reason} />
      </td>
      <td>
        <IndicatorValue value={item.difficulty} reason={item.reason} machineOnly />
      </td>
      <td>
        <IndicatorValue value={item.discrimination} reason={item.reason} machineOnly />
      </td>
      <td>
        {item.flags.length === 0 ? (
          <span className="text-base-content/60">—</span>
        ) : (
          <span className="flex flex-wrap gap-1">
            {item.flags.map((flag) => (
              <span key={flag} className="badge badge-outline whitespace-nowrap">
                {itemFlagLabel(flag)}
              </span>
            ))}
          </span>
        )}
      </td>
      <td className="whitespace-nowrap">{item.answered}</td>
    </tr>
  );
}

function RateCell({ value, reason }: { value: number | null; reason: string | null }) {
  const text = formatRate(value);
  if (text === null) {
    return <IndicatorValue value={null} reason={reason} machineOnly />;
  }
  return <span className="whitespace-nowrap">{text}</span>;
}

function Distractors({ item }: { item: AnalyticsItem }) {
  return (
    <div className="space-y-2">
      <h4 className="text-sm font-semibold">
        Ítem {item.position + 1} · {questionTypeLabel(item.type)}
      </h4>
      <ul className="space-y-2">
        {item.distractors.map((distractor, index) => {
          const rate = formatRate(distractor.rate);
          const percent =
            distractor.rate === null
              ? null
              : distractor.rate <= 1
                ? distractor.rate * 100
                : distractor.rate;
          const letter = optionLetter(index);
          return (
            <li key={distractor.option_id} className="space-y-1">
              <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
                <span className="font-mono font-semibold" title={distractor.option_id}>
                  {distractor.label || letter}
                </span>
                <span>
                  {distractor.count} respuestas
                  {rate === null ? "" : ` · ${rate}`}
                </span>
              </div>
              {percent === null ? null : (
                <progress
                  className="progress progress-primary w-full"
                  value={Math.round(percent * 10) / 10}
                  max={100}
                  aria-label={`Opción ${distractor.label || letter}: ${rate ?? ""}`}
                />
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function ReliabilityBlock({ reliability }: { reliability: Reliability }) {
  return (
    <section
      role="region"
      aria-label="Confiabilidad"
      className="card border border-base-300 bg-base-100"
    >
      <div className="card-body gap-3">
        <h3 className="card-title text-lg">Confiabilidad</h3>
        <dl className="grid gap-3 sm:grid-cols-3">
          <div>
            <dt className="text-xs font-semibold uppercase tracking-wide text-base-content/70">
              Alfa de Cronbach
            </dt>
            <dd className="text-lg font-bold">
              <IndicatorValue value={reliability.alpha} reason={reliability.reason} />
            </dd>
          </div>
          <div>
            <dt className="text-xs font-semibold uppercase tracking-wide text-base-content/70">
              Ítems comparables (K)
            </dt>
            <dd className="text-lg font-bold">
              {reliability.k === null ? "—" : reliability.k}
            </dd>
          </div>
          <div>
            <dt className="text-xs font-semibold uppercase tracking-wide text-base-content/70">
              Casos completos (n)
            </dt>
            <dd className="text-lg font-bold">
              {reliability.n === null ? "—" : reliability.n}
            </dd>
          </div>
        </dl>
        <p className="text-sm leading-relaxed text-base-content/70">
          El alfa no prueba validez: sólo describe la consistencia interna de esta muestra. En
          muestras pequeñas es inestable y con K menor que dos o sin varianza no se calcula.
        </p>
      </div>
    </section>
  );
}

export function AnalyticsPanel({
  analytics,
  loading,
  error,
  policy,
  onPolicyChange,
  attemptId,
  onAttemptChange,
  attempts,
  attemptsLoading,
  needsAttempt,
  onReload,
}: AnalyticsPanelProps) {
  const distractorItems = (analytics?.items ?? []).filter(
    (item) => item.distractors.length > 0,
  );

  return (
    <section aria-labelledby="f6-analytics-title" className="space-y-6">
      <SectionHeading id="f6-analytics-title" title="Analítica del instrumento">
        Indicadores calculados sobre los intentos elegibles de esta asignación. El intento oficial
        sólo se usa para analizar: no modifica ninguna nota ya registrada.
      </SectionHeading>

      <Note>
        Un indicador sin denominador válido se muestra como «No calculable» con su motivo:
        <span className="font-mono"> insufficient_n</span>,{" "}
        <span className="font-mono">no_variance</span> o{" "}
        <span className="font-mono">insufficient_items</span>. Una discriminación negativa se marca
        para revisión y no afirma que la clave sea incorrecta.
      </Note>

      <div className="flex flex-wrap items-end gap-4">
        <div className="space-y-1">
          <label className="label" htmlFor="f6-policy">
            Intento oficial para la analítica
          </label>
          <select
            id="f6-policy"
            className="select w-full sm:min-w-56"
            value={policy}
            onChange={(event) => {
              const next = event.target.value;
              if (next === "last" || next === "best" || next === "selected") {
                onPolicyChange(next);
              }
            }}
          >
            {OFFICIAL_POLICIES.map((option) => (
              <option key={option} value={option}>
                {POLICY_LABELS[option]}
              </option>
            ))}
          </select>
        </div>

        {policy === "selected" ? (
          <div className="space-y-1">
            <label className="label" htmlFor="f6-attempt">
              Intento elegido
            </label>
            <select
              id="f6-attempt"
              className="select w-full sm:min-w-64"
              value={attemptId}
              disabled={attemptsLoading || attempts.length === 0}
              onChange={(event) => onAttemptChange(event.target.value)}
            >
              <option value="">Elegí un intento</option>
              {attempts.map((attempt) => (
                <option key={attempt.attempt_id ?? attempt.student_id} value={attempt.attempt_id ?? ""}>
                  {attempt.first_name} {attempt.last_name} ·{" "}
                  {attempt.score === null ? "sin nota" : attempt.score}
                </option>
              ))}
            </select>
          </div>
        ) : null}
      </div>

      {policy === "selected" ? (
        <Note tone="warning">
          El intento seleccionado lo elegís vos: la aplicación no lo infiere ni lo completa sola.
          {attempts.length === 0 && !attemptsLoading
            ? " Esta asignación todavía no tiene intentos registrados."
            : ""}
        </Note>
      ) : null}

      {needsAttempt ? (
        <EmptyState>
          Elegí un intento explícito para ver la analítica con la política «Intento seleccionado».
        </EmptyState>
      ) : null}

      {error ? <F6Alert error={error} onRetry={onReload} /> : null}
      {loading ? <LoadingBlock label="Calculando indicadores" /> : null}

      {analytics && !needsAttempt ? (
        <>
          <Counts view={analytics} />
          <p className="text-sm text-base-content/70">
            Política aplicada: <strong>{POLICY_LABELS[analytics.policy]}</strong>. Generado el{" "}
            {formatDateTime(analytics.generated_at)}.
          </p>

          {analytics.items.length === 0 ? (
            <EmptyState>
              La asignación no tiene ítems con intentos elegibles para este período.
            </EmptyState>
          ) : (
            <Panel
              id="f6-analytics-items"
              title="Indicadores por ítem"
              description="Acierto y parcial se calculan sobre respuestas calificadas; dificultad es la proporción de acierto (menor = más difícil) y la discriminación es la correlación ítem-total corregida."
            >
              <div className="overflow-x-auto">
                <table className="table table-sm">
                  <caption className="sr-only">
                    Indicadores por ítem con n respondidas, banderas y motivo cuando un valor no se
                    puede calcular.
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">Ítem</th>
                      <th scope="col">Tipo</th>
                      <th scope="col">Puntos</th>
                      <th scope="col">Acierto</th>
                      <th scope="col">Parcial</th>
                      <th scope="col">Dificultad</th>
                      <th scope="col">Discriminación</th>
                      <th scope="col">Banderas</th>
                      <th scope="col">Respondidas</th>
                    </tr>
                  </thead>
                  <tbody>
                    {analytics.items.map((item) => (
                      <ItemRow key={item.item_id} item={item} />
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
          )}

          {distractorItems.length > 0 ? (
            <Panel
              id="f6-analytics-distractors"
              title="Distractores por opción"
              description="El conteo es por opción elegida y puede sumar más de 100 % en selección múltiple."
            >
              <div className="grid gap-6 md:grid-cols-2">
                {distractorItems.map((item) => (
                  <Distractors key={item.item_id} item={item} />
                ))}
              </div>
            </Panel>
          ) : null}

          <ReliabilityBlock reliability={analytics.reliability} />

          <p className="text-sm text-base-content/70">
            La analítica se calcula sobre {analytics.n.eligible} intentos elegibles; las notas del
            libro siguen siendo las confirmadas por el servidor.
          </p>
        </>
      ) : null}

      {!analytics && !loading && !error && !needsAttempt ? (
        <EmptyState>Elegí una asignación para ver sus indicadores.</EmptyState>
      ) : null}

      {analytics && analytics.items.length > 0 ? (
        <p className="text-sm text-base-content/70">
          Dificultad mostrada como proporción: 0.65 o más también marca el ítem como difícil para la
          pestaña «Repaso».
        </p>
      ) : null}
    </section>
  );
}
