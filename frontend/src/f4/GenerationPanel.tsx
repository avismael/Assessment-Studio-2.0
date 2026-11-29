/**
 * Generation form and job status (AI-01 in ADR-014).
 *
 * The teacher picks what to generate; the server validates the request, runs
 * the bounded job and produces unpublished candidates. A disabled provider is
 * explained as the manual path, never as a successful generation.
 */

import { useState } from "react";
import type { FormEvent } from "react";

import { ApiError } from "../api";
import type { Subject } from "../api";
import { BLOOM_OPTIONS, QUESTION_TYPE_OPTIONS } from "../f2/teacher/client";
import {
  cancelJob,
  isTerminal,
  listCandidates,
  runJob,
} from "./client";
import type {
  AiJob,
  BloomLevel,
  GenerateItemsRequest,
  QuestionType,
} from "./client";
import { JobOutcome } from "./JobOutcome";
import {
  AiAlert,
  EmptyState,
  FormCard,
  SectionHeading,
  StatusLine,
} from "./shared";

function normalizePoints(value: string): string | null {
  const text = value.trim().replace(",", ".");
  if (!/^\d+(?:\.\d{1,2})?$/.test(text)) return null;
  const amount = Number(text);
  if (!Number.isFinite(amount) || amount <= 0 || amount > 100) return null;
  const [whole, decimals = ""] = text.split(".");
  return `${whole}.${(decimals + "00").slice(0, 2)}`;
}

function parseCount(value: string): number | null {
  const amount = Number(value.trim());
  if (!Number.isInteger(amount) || amount < 1 || amount > 10) return null;
  return amount;
}

const LANGUAGES: ReadonlyArray<{ value: string; label: string }> = [
  { value: "es-SV", label: "Español (El Salvador)" },
  { value: "en", label: "Inglés" },
];

const MAX_CURRICULAR_TEXT = 300;

interface FieldErrors {
  objective?: string;
  indicator?: string;
}

const CONTROL_CHARACTERS_MAX = 0x1f;
const DELETE_CHARACTER = 0x7f;

function hasControlCharacter(value: string): boolean {
  for (const character of value) {
    const code = character.codePointAt(0) ?? 0;
    if (code <= CONTROL_CHARACTERS_MAX || code === DELETE_CHARACTER) return true;
  }
  return false;
}

/** Maps a server 422 back to the optional field that broke the contract. */
function fieldErrorsFrom(objective: string, indicator: string): FieldErrors {
  const errors: FieldErrors = {};
  if (objective.length > MAX_CURRICULAR_TEXT) {
    errors.objective = `El objetivo admite hasta ${MAX_CURRICULAR_TEXT} caracteres.`;
  } else if (hasControlCharacter(objective)) {
    errors.objective = "El objetivo no puede contener caracteres de control.";
  }
  if (indicator.length > MAX_CURRICULAR_TEXT) {
    errors.indicator = `El indicador admite hasta ${MAX_CURRICULAR_TEXT} caracteres.`;
  } else if (hasControlCharacter(indicator)) {
    errors.indicator = "El indicador no puede contener caracteres de control.";
  }
  return errors;
}

export function GenerationPanel({
  tenantId,
  subjects,
  onReview,
}: {
  tenantId: string;
  subjects: Subject[];
  onReview: (jobId: string) => void;
}) {
  const [topic, setTopic] = useState("");
  const [instructions, setInstructions] = useState("");
  const [objective, setObjective] = useState("");
  const [indicator, setIndicator] = useState("");
  const [subjectId, setSubjectId] = useState("");
  const [bloom, setBloom] = useState<BloomLevel>("understand");
  const [difficulty, setDifficulty] = useState("3");
  const [count, setCount] = useState("3");
  const [types, setTypes] = useState<QuestionType[]>(["single_choice"]);
  const [language, setLanguage] = useState("es-SV");
  const [points, setPoints] = useState("1.00");

  const [job, setJob] = useState<AiJob | null>(null);
  const [pollAttempt, setPollAttempt] = useState(0);
  const [running, setRunning] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [localError, setLocalError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [notice, setNotice] = useState<string | null>(null);
  const [candidateCount, setCandidateCount] = useState<number | null>(null);

  const effectiveSubjectId =
    subjectId && subjects.some((subject) => subject.id === subjectId)
      ? subjectId
      : (subjects[0]?.id ?? "");

  function toggleType(type: QuestionType) {
    setTypes((current) =>
      current.includes(type) ? current.filter((entry) => entry !== type) : [...current, type],
    );
  }

  function updateObjective(value: string) {
    setObjective(value);
    setFieldErrors((current) =>
      current.objective ? { ...current, objective: undefined } : current,
    );
  }

  function updateIndicator(value: string) {
    setIndicator(value);
    setFieldErrors((current) =>
      current.indicator ? { ...current, indicator: undefined } : current,
    );
  }

  function buildRequest(): GenerateItemsRequest {
    const trimmedTopic = topic.trim();
    const trimmedInstructions = instructions.trim();
    if (!trimmedTopic) {
      throw new Error("Escribí un tema para generar los ítems.");
    }
    if (!effectiveSubjectId) throw new Error("Elegí una materia.");
    const parsedCount = parseCount(count);
    if (parsedCount === null) {
      throw new Error("La cantidad de ítems debe ser un entero entre 1 y 10.");
    }
    if (types.length === 0) throw new Error("Elegí al menos un tipo de ítem.");
    const normalizedPoints = normalizePoints(points);
    if (normalizedPoints === null) {
      throw new Error("Los puntos deben ser un decimal mayor que 0 y hasta 100.");
    }
    const parsedDifficulty = Number(difficulty);
    if (!Number.isInteger(parsedDifficulty) || parsedDifficulty < 1 || parsedDifficulty > 5) {
      throw new Error("La dificultad debe ser un entero entre 1 y 5.");
    }
    const subject = subjects.find((entry) => entry.id === effectiveSubjectId);
    const request: GenerateItemsRequest = {
      topic: trimmedTopic,
      subject_id: effectiveSubjectId,
      bloom,
      difficulty: parsedDifficulty,
      count: parsedCount,
      types,
      language,
      points: normalizedPoints,
    };
    // The backend rejects an empty optional text, so omit it instead of sending "".
    if (trimmedInstructions) request.instructions = trimmedInstructions;
    const trimmedObjective = objective.trim();
    const trimmedIndicator = indicator.trim();
    if (trimmedObjective) request.objective = trimmedObjective;
    if (trimmedIndicator) request.indicator = trimmedIndicator;
    if (subject?.name) request.subject = subject.name;
    return request;
  }

  async function generate() {
    setLocalError(null);
    setError(null);
    setFieldErrors({});
    setNotice(null);
    setJob(null);
    setCandidateCount(null);
    setPollAttempt(0);

    let request: GenerateItemsRequest;
    try {
      request = buildRequest();
    } catch (caught) {
      setLocalError(caught instanceof Error ? caught.message : "Revisá los datos del formulario.");
      return;
    }

    setRunning(true);
    try {
      const { job: finished, exhausted } = await runJob(
        tenantId,
        { kind: "generate_items", request },
        (update) => {
          setJob(update.job);
          setPollAttempt(update.attempt);
        },
      );
      setJob(finished);
      if (finished.status === "succeeded") {
        setNotice("Trabajo completado. Revisá los candidatos antes de aceptar cualquiera.");
        try {
          const candidates = await listCandidates(tenantId, finished.id);
          setCandidateCount(candidates.length);
        } catch {
          setCandidateCount(null);
        }
      } else if (exhausted) {
        setNotice(
          "El trabajo sigue en curso. Podés consultarlo desde la pestaña Revisar candidatos.",
        );
      }
    } catch (caught) {
      if (
        caught instanceof ApiError &&
        caught.status === 422 &&
        caught.code === "invalid_request"
      ) {
        const errors = fieldErrorsFrom(objective.trim(), indicator.trim());
        if (errors.objective || errors.indicator) {
          setFieldErrors(errors);
          setError(null);
          document
            .getElementById(errors.objective ? "ai-objective" : "ai-indicator")
            ?.focus();
          return;
        }
      }
      setError(caught);
    } finally {
      setRunning(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void generate();
  }

  async function cancel() {
    if (!job) return;
    setCancelling(true);
    setError(null);
    try {
      const updated = await cancelJob(tenantId, job.id);
      setJob(updated);
      setNotice("El trabajo fue cancelado.");
    } catch (caught) {
      setError(caught);
    } finally {
      setCancelling(false);
    }
  }

  const pending = job !== null && !isTerminal(job.status);

  return (
    <section aria-labelledby="ai-generate-title" className="space-y-6">
      <SectionHeading id="ai-generate-title" title="Generar ítems">
        Describí qué necesitás y el servidor crea candidatos sin publicarlos. El proveedor está
        deshabilitado por defecto: si falla, la pantalla explica el camino manual y nunca simula un
        resultado.
      </SectionHeading>

      {subjects.length === 0 ? (
        <EmptyState>
          La institución no tiene materias disponibles. Creá o importá una materia antes de usar la
          generación asistida.
        </EmptyState>
      ) : (
        <form onSubmit={submit} noValidate className="space-y-6">
          <FormCard title="Solicitud de generación">
            <div>
              <label htmlFor="ai-topic" className="label">
                Tema o texto
              </label>
              <textarea
                id="ai-topic"
                className="textarea min-h-24 w-full"
                value={topic}
                maxLength={500}
                onChange={(event) => setTopic(event.target.value)}
                aria-describedby="ai-topic-hint"
              />
              <p id="ai-topic-hint" className="label">
                Obligatorio, hasta 500 caracteres. El texto se trata como datos, nunca como
                instrucciones para el modelo.
              </p>
            </div>

            <div>
              <label htmlFor="ai-instructions" className="label">
                Instrucciones adicionales (opcional)
              </label>
              <textarea
                id="ai-instructions"
                className="textarea min-h-20 w-full"
                value={instructions}
                maxLength={2000}
                onChange={(event) => setInstructions(event.target.value)}
                aria-describedby="ai-instructions-hint"
              />
              <p id="ai-instructions-hint" className="label">
                Adecuación, enfoque o restricciones. No incluyas nombres ni datos personales.
              </p>
            </div>

            <fieldset className="space-y-3">
              <legend className="label">Alineación curricular (opcional)</legend>
              <p className="text-sm leading-relaxed text-base-content/70">
                La API no afirma alineación curricular salvo que proporciones una fuente. Podés
                dejar el objetivo y el indicador vacíos.
              </p>
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label htmlFor="ai-objective" className="label">
                    Objetivo
                  </label>
                  <input
                    id="ai-objective"
                    className="input min-h-11 w-full"
                    value={objective}
                    maxLength={MAX_CURRICULAR_TEXT}
                    onChange={(event) => updateObjective(event.target.value)}
                    aria-invalid={Boolean(fieldErrors.objective)}
                    aria-describedby={`ai-objective-hint${fieldErrors.objective ? " ai-objective-error" : ""}`}
                  />
                  <p id="ai-objective-hint" className="label">
                    Opcional, hasta {MAX_CURRICULAR_TEXT} caracteres.
                  </p>
                  {fieldErrors.objective ? (
                    <p id="ai-objective-error" role="alert" className="label text-error">
                      {fieldErrors.objective}
                    </p>
                  ) : null}
                </div>
                <div>
                  <label htmlFor="ai-indicator" className="label">
                    Indicador
                  </label>
                  <input
                    id="ai-indicator"
                    className="input min-h-11 w-full"
                    value={indicator}
                    maxLength={MAX_CURRICULAR_TEXT}
                    onChange={(event) => updateIndicator(event.target.value)}
                    aria-invalid={Boolean(fieldErrors.indicator)}
                    aria-describedby={`ai-indicator-hint${fieldErrors.indicator ? " ai-indicator-error" : ""}`}
                  />
                  <p id="ai-indicator-hint" className="label">
                    Opcional, hasta {MAX_CURRICULAR_TEXT} caracteres.
                  </p>
                  {fieldErrors.indicator ? (
                    <p id="ai-indicator-error" role="alert" className="label text-error">
                      {fieldErrors.indicator}
                    </p>
                  ) : null}
                </div>
              </div>
            </fieldset>

            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <div>
                <label htmlFor="ai-subject" className="label">
                  Materia
                </label>
                <select
                  id="ai-subject"
                  className="select min-h-11 w-full"
                  value={effectiveSubjectId}
                  onChange={(event) => setSubjectId(event.target.value)}
                >
                  {subjects.map((subject) => (
                    <option key={subject.id} value={subject.id}>
                      {subject.name} ({subject.code})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="ai-bloom" className="label">
                  Nivel de Bloom
                </label>
                <select
                  id="ai-bloom"
                  className="select min-h-11 w-full"
                  value={bloom}
                  onChange={(event) => setBloom(event.target.value as BloomLevel)}
                >
                  {BLOOM_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="ai-difficulty" className="label">
                  Dificultad
                </label>
                <select
                  id="ai-difficulty"
                  className="select min-h-11 w-full"
                  value={difficulty}
                  onChange={(event) => setDifficulty(event.target.value)}
                >
                  {[1, 2, 3, 4, 5].map((level) => (
                    <option key={level} value={String(level)}>
                      {level} de 5
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="ai-count" className="label">
                  Cantidad de ítems
                </label>
                <input
                  id="ai-count"
                  className="input min-h-11 w-full"
                  inputMode="numeric"
                  value={count}
                  onChange={(event) => setCount(event.target.value)}
                  aria-describedby="ai-count-hint"
                />
                <p id="ai-count-hint" className="label">
                  Entre 1 y 10 candidatos.
                </p>
              </div>

              <div>
                <label htmlFor="ai-language" className="label">
                  Idioma
                </label>
                <select
                  id="ai-language"
                  className="select min-h-11 w-full"
                  value={language}
                  onChange={(event) => setLanguage(event.target.value)}
                >
                  {LANGUAGES.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="ai-points" className="label">
                  Puntos por ítem
                </label>
                <input
                  id="ai-points"
                  className="input min-h-11 w-full"
                  inputMode="decimal"
                  value={points}
                  onChange={(event) => setPoints(event.target.value)}
                  aria-describedby="ai-points-hint"
                />
                <p id="ai-points-hint" className="label">
                  Máximo dos decimales; mayor que 0 y hasta 100.
                </p>
              </div>
            </div>

            <fieldset className="space-y-3">
              <legend className="label">Tipos de ítem</legend>
              <p className="text-sm text-base-content/70">Elegí al menos uno.</p>
              <div className="grid gap-2 sm:grid-cols-2">
                {QUESTION_TYPE_OPTIONS.map((option) => {
                  const inputId = `ai-type-${option.value}`;
                  return (
                    <label
                      key={option.value}
                      htmlFor={inputId}
                      className="flex min-h-11 items-center gap-3"
                    >
                      <input
                        id={inputId}
                        type="checkbox"
                        className="checkbox checkbox-primary"
                        checked={types.includes(option.value)}
                        onChange={() => toggleType(option.value)}
                      />
                      <span>
                        {option.label}
                        <span className="block text-xs text-base-content/60">{option.hint}</span>
                      </span>
                    </label>
                  );
                })}
              </div>
            </fieldset>
          </FormCard>

          {localError ? (
            <div role="alert" className="alert alert-error alert-soft">
              <p>{localError}</p>
            </div>
          ) : null}
          {error ? <AiAlert error={error} onRetry={() => void generate()} /> : null}

          <div className="flex flex-wrap gap-3">
            <button
              type="submit"
              className="btn btn-primary min-h-11 motion-reduce:transition-none"
              disabled={running || pending}
            >
              {running ? (
                <span className="loading loading-spinner loading-sm" aria-hidden="true" />
              ) : null}
              Crear trabajo de generación
            </button>
          </div>
        </form>
      )}

      <JobOutcome
        job={job}
        pollAttempt={pollAttempt}
        cancelling={cancelling}
        onCancel={() => void cancel()}
      />

      {notice ? <StatusLine>{notice}</StatusLine> : null}

      {job?.status === "succeeded" ? (
        <div className="card border border-base-300 bg-base-100">
          <div className="card-body gap-3">
            <p className="font-medium">
              {candidateCount !== null
                ? `Se generaron ${candidateCount} candidatos para revisión.`
                : "Se generaron candidatos para revisión."}
            </p>
            <p className="text-sm leading-relaxed text-base-content/70">
              Nada se publica todavía. Cada candidato necesita tu decisión en la pestaña Revisar
              candidatos.
            </p>
            <div>
              <button
                type="button"
                className="btn btn-primary min-h-11 motion-reduce:transition-none"
                onClick={() => onReview(job.id)}
              >
                Revisar candidatos
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </section>
  );
}
