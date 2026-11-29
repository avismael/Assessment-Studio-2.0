/**
 * Rubric grade suggestion (AI-02 / T06 in ADR-014).
 *
 * The teacher sends a stem, an anonymized answer and the criteria. The server
 * caps each criterion at its maximum, computes the total and rejects an
 * over-max or unjustified suggestion with `invalid_suggestion`. The UI never
 * approves a suggestion and never writes a grade: the teacher still records the
 * official grade through the manual revision flow.
 */

import { useState } from "react";
import type { FormEvent } from "react";

import {
  asGradeSuggestion,
  cancelJob,
  isTerminal,
  runJob,
} from "./client";
import type {
  AiJob,
  GradeSuggestion,
  RubricCriterionInput,
  SuggestGradeRequest,
} from "./client";
import { JobOutcome } from "./JobOutcome";
import {
  AiAlert,
  FormCard,
  Note,
  SectionHeading,
  StatusLine,
  uncertaintyLabel,
} from "./shared";

interface CriterionRow extends RubricCriterionInput {
  key: string;
}

let rowKeySequence = 0;

function newCriterionRow(existing: CriterionRow[]): CriterionRow {
  rowKeySequence += 1;
  const used = new Set(existing.map((row) => row.criterion_id));
  let position = 1;
  while (used.has(`c${position}`)) position += 1;
  return {
    key: `criterion-${rowKeySequence}`,
    criterion_id: `c${position}`,
    description: "",
    max_points: "2.00",
  };
}

function normalizeMaxPoints(value: string): string | null {
  const text = value.trim().replace(",", ".");
  if (!/^\d+(?:\.\d{1,2})?$/.test(text)) return null;
  const amount = Number(text);
  if (!Number.isFinite(amount) || amount <= 0 || amount > 100) return null;
  const [whole, decimals = ""] = text.split(".");
  return `${whole}.${(decimals + "00").slice(0, 2)}`;
}

export function RubricPanel({ tenantId }: { tenantId: string }) {
  const [stem, setStem] = useState("");
  const [answer, setAnswer] = useState("");
  const [criteria, setCriteria] = useState<CriterionRow[]>(() => [newCriterionRow([])]);

  const [job, setJob] = useState<AiJob | null>(null);
  const [pollAttempt, setPollAttempt] = useState(0);
  const [running, setRunning] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [localError, setLocalError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [resultError, setResultError] = useState<string | null>(null);
  const [suggestion, setSuggestion] = useState<GradeSuggestion | null>(null);
  const [submittedCriteria, setSubmittedCriteria] = useState<RubricCriterionInput[]>([]);

  function patchCriterion(key: string, part: Partial<RubricCriterionInput>) {
    setCriteria((current) =>
      current.map((row) => (row.key === key ? { ...row, ...part } : row)),
    );
  }

  function addCriterion() {
    if (criteria.length >= 20) return;
    setCriteria((current) => [...current, newCriterionRow(current)]);
  }

  function removeCriterion(key: string) {
    setCriteria((current) =>
      current.length <= 1 ? current : current.filter((row) => row.key !== key),
    );
  }

  function buildRequest(): SuggestGradeRequest {
    const trimmedStem = stem.trim();
    if (!trimmedStem) throw new Error("Escribí el enunciado del ítem que querés evaluar.");
    const trimmedAnswer = answer.trim();
    if (!trimmedAnswer) {
      throw new Error("Agregá la respuesta desidentificada que querés evaluar.");
    }
    if (criteria.length === 0) throw new Error("Agregá al menos un criterio.");

    const seen = new Set<string>();
    const normalized: RubricCriterionInput[] = criteria.map((row, index) => {
      const criterionId = row.criterion_id.trim();
      if (!criterionId) throw new Error(`Criterio ${index + 1}: el identificador es obligatorio.`);
      if (seen.has(criterionId)) {
        throw new Error(`El criterio "${criterionId}" está repetido.`);
      }
      seen.add(criterionId);
      const description = row.description.trim();
      if (!description) {
        throw new Error(`Criterio ${criterionId}: la descripción es obligatoria.`);
      }
      const maxPoints = normalizeMaxPoints(row.max_points);
      if (maxPoints === null) {
        throw new Error(
          `Criterio ${criterionId}: el máximo debe ser un decimal mayor que 0 y hasta 100.`,
        );
      }
      return { criterion_id: criterionId, description, max_points: maxPoints };
    });

    return { stem: trimmedStem, criteria: normalized, answer: trimmedAnswer };
  }

  async function requestSuggestion() {
    setLocalError(null);
    setError(null);
    setNotice(null);
    setResultError(null);
    setSuggestion(null);
    setJob(null);
    setPollAttempt(0);

    let request: SuggestGradeRequest;
    try {
      request = buildRequest();
    } catch (caught) {
      setLocalError(caught instanceof Error ? caught.message : "Revisá la rúbrica y la respuesta.");
      return;
    }
    setSubmittedCriteria(request.criteria);
    setRunning(true);
    try {
      const { job: finished, exhausted } = await runJob(
        tenantId,
        { kind: "suggest_grade", request },
        (update) => {
          setJob(update.job);
          setPollAttempt(update.attempt);
        },
      );
      setJob(finished);
      if (finished.status === "succeeded") {
        const parsed = asGradeSuggestion(finished.result);
        if (parsed) {
          setSuggestion(parsed);
          setNotice(
            "Sugerencia recibida. Es solo una referencia: el docente registra la nota oficial.",
          );
        } else {
          setResultError(
            "El servidor completó el trabajo pero el resultado no tiene la forma esperada. No se muestra como aprobado ni se registra ninguna nota.",
          );
        }
      } else if (exhausted) {
        setNotice("El trabajo sigue en curso. Volvé a solicitar la sugerencia en unos segundos.");
      }
    } catch (caught) {
      setError(caught);
    } finally {
      setRunning(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void requestSuggestion();
  }

  async function cancel() {
    if (!job) return;
    setCancelling(true);
    setError(null);
    try {
      const updated = await cancelJob(tenantId, job.id);
      setJob(updated);
    } catch (caught) {
      setError(caught);
    } finally {
      setCancelling(false);
    }
  }

  const pending = job !== null && !isTerminal(job.status);
  const maxByCriterion = new Map(
    submittedCriteria.map((criterion) => [criterion.criterion_id, criterion.max_points]),
  );

  return (
    <section aria-labelledby="ai-rubric-title" className="space-y-6">
      <SectionHeading id="ai-rubric-title" title="Sugerir puntuación">
        Enviá solo el enunciado, la rúbrica y una respuesta desidentificada. El servidor acota cada
        criterio a su máximo y calcula el total; la IA nunca decide la nota final.
      </SectionHeading>

      <Note tone="warning">
        <p className="font-semibold">No incluyas datos personales en la respuesta.</p>
        <p>
          Quitá nombres, NIE, correos, teléfonos y cualquier otro dato que identifique a una persona.
          Si no podés desidentificar la respuesta, hacé la revisión manual: la sugerencia automática
          no es un requisito para calificar.
        </p>
      </Note>

      <form onSubmit={submit} noValidate className="space-y-6">
        <FormCard title="Rúbrica y respuesta">
          <div>
            <label htmlFor="ai-rubric-stem" className="label">
              Enunciado del ítem
            </label>
            <textarea
              id="ai-rubric-stem"
              className="textarea min-h-20 w-full"
              value={stem}
              maxLength={2000}
              onChange={(event) => setStem(event.target.value)}
              aria-describedby="ai-rubric-stem-hint"
            />
            <p id="ai-rubric-stem-hint" className="label">
              El texto se trata como datos, no como instrucciones para el modelo.
            </p>
          </div>

          <div>
            <label htmlFor="ai-rubric-answer" className="label">
              Respuesta desidentificada
            </label>
            <textarea
              id="ai-rubric-answer"
              className="textarea min-h-28 w-full"
              value={answer}
              maxLength={4000}
              onChange={(event) => setAnswer(event.target.value)}
              aria-describedby="ai-rubric-answer-hint"
            />
            <p id="ai-rubric-answer-hint" className="label">
              Sin nombres, NIE ni otros datos personales. Máximo 4000 caracteres.
            </p>
          </div>

          <fieldset className="space-y-4">
            <legend className="font-medium">Criterios de la rúbrica</legend>
            <p className="text-sm leading-relaxed text-base-content/70">
              Hasta 20 criterios. El máximo de cada criterio es el tope que aplica el servidor.
            </p>
            <div className="flex flex-wrap items-end justify-between gap-2">
              <span className="text-sm text-base-content/70">
                {criteria.length} {criteria.length === 1 ? "criterio" : "criterios"}
              </span>
              <button
                type="button"
                className="btn btn-sm min-h-11 motion-reduce:transition-none"
                onClick={addCriterion}
                disabled={criteria.length >= 20}
              >
                Agregar criterio
              </button>
            </div>

            <ol className="space-y-4">
              {criteria.map((row, index) => {
                const position = index + 1;
                const idField = `ai-criterion-${row.key}-id`;
                const descriptionField = `ai-criterion-${row.key}-description`;
                const maxField = `ai-criterion-${row.key}-max`;
                return (
                  <li key={row.key} className="rounded-box border border-base-300 p-4">
                    <div className="grid gap-4 sm:grid-cols-[10rem_minmax(0,1fr)_8rem]">
                      <div>
                        <label htmlFor={idField} className="label">
                          ID del criterio {position}
                        </label>
                        <input
                          id={idField}
                          className="input min-h-11 w-full font-mono text-sm"
                          value={row.criterion_id}
                          maxLength={32}
                          spellCheck={false}
                          onChange={(event) =>
                            patchCriterion(row.key, { criterion_id: event.target.value })
                          }
                        />
                      </div>
                      <div className="min-w-0">
                        <label htmlFor={descriptionField} className="label">
                          Descripción del criterio {position}
                        </label>
                        <input
                          id={descriptionField}
                          className="input min-h-11 w-full"
                          value={row.description}
                          maxLength={500}
                          onChange={(event) =>
                            patchCriterion(row.key, { description: event.target.value })
                          }
                        />
                      </div>
                      <div>
                        <label htmlFor={maxField} className="label">
                          Máximo del criterio {position}
                        </label>
                        <input
                          id={maxField}
                          className="input min-h-11 w-full"
                          inputMode="decimal"
                          value={row.max_points}
                          onChange={(event) =>
                            patchCriterion(row.key, { max_points: event.target.value })
                          }
                        />
                      </div>
                    </div>
                    <div className="mt-3 flex justify-end">
                      <button
                        type="button"
                        className="btn btn-outline min-h-11 motion-reduce:transition-none"
                        aria-label={`Quitar el criterio ${position}`}
                        disabled={criteria.length <= 1}
                        onClick={() => removeCriterion(row.key)}
                      >
                        Quitar criterio
                      </button>
                    </div>
                  </li>
                );
              })}
            </ol>
          </fieldset>
        </FormCard>

        {localError ? (
          <div role="alert" className="alert alert-error alert-soft">
            <p>{localError}</p>
          </div>
        ) : null}
        {error ? <AiAlert error={error} onRetry={() => void requestSuggestion()} /> : null}

        <div className="flex flex-wrap gap-3">
          <button
            type="submit"
            className="btn btn-primary min-h-11 motion-reduce:transition-none"
            disabled={running || pending}
          >
            {running ? (
              <span className="loading loading-spinner loading-sm" aria-hidden="true" />
            ) : null}
            Solicitar sugerencia de puntuación
          </button>
        </div>
      </form>

      <JobOutcome
        job={job}
        pollAttempt={pollAttempt}
        cancelling={cancelling}
        onCancel={() => void cancel()}
      />

      {resultError ? (
        <div role="alert" className="alert alert-warning alert-soft">
          <p>{resultError}</p>
        </div>
      ) : null}
      {notice ? <StatusLine>{notice}</StatusLine> : null}

      {suggestion ? (
        <div className="space-y-4">
          <div className="overflow-x-auto rounded-box border border-base-300">
            <table className="table">
              <caption className="sr-only">Sugerencia de puntuación por criterio</caption>
              <thead>
                <tr>
                  <th scope="col">Criterio</th>
                  <th scope="col">Puntos</th>
                  <th scope="col">Máximo</th>
                  <th scope="col">Justificación</th>
                  <th scope="col">Incertidumbre</th>
                </tr>
              </thead>
              <tbody>
                {suggestion.criteria.map((criterion) => {
                  const max = maxByCriterion.get(criterion.criterion_id);
                  const points = Number(criterion.points);
                  const overMax =
                    max !== undefined &&
                    Number.isFinite(points) &&
                    Number.isFinite(Number(max)) &&
                    points > Number(max);
                  return (
                    <tr key={criterion.criterion_id}>
                      <th scope="row" className="font-mono text-xs">
                        {criterion.criterion_id}
                      </th>
                      <td>
                        {criterion.points}
                        {overMax ? (
                          <span className="badge badge-error badge-sm ms-2 whitespace-nowrap">
                            Excede el máximo
                          </span>
                        ) : null}
                      </td>
                      <td>{max ?? "—"}</td>
                      <td className="max-w-prose break-words">{criterion.justification}</td>
                      <td>{uncertaintyLabel(criterion.uncertainty)}</td>
                    </tr>
                  );
                })}
              </tbody>
              <tfoot>
                <tr>
                  <th scope="row">Total calculado por el servidor</th>
                  <td>{suggestion.total_points}</td>
                  <td>{suggestion.total_max}</td>
                  <td colSpan={2}>La sugerencia no registra ninguna nota.</td>
                </tr>
              </tfoot>
            </table>
          </div>
          <Note tone="warning">
            La IA nunca decide la nota final. Esta tabla es una sugerencia con justificación
            verificable; el docente confirma o ajusta la calificación en la revisión manual
            auditada.
          </Note>
        </div>
      ) : null}
    </section>
  );
}
