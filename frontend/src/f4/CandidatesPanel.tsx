/**
 * Candidate review for a generation job (AI-01 / AI-02 in ADR-014).
 *
 * Candidates are never published. The teacher edits the question content with
 * the same authoring model as the manual bank, accepts it (which creates a new
 * question version owned by the teacher) or rejects it with a rationale.
 */

import { useEffect, useState } from "react";

import type { Subject } from "../api";
import { QUESTION_TYPE_OPTIONS, questionTypeLabel, formatDateTime } from "../f2/teacher/client";
import type { QuestionContentInput, QuestionDetail } from "../f2/teacher/client";
import { QuestionEditor } from "../f2/teacher/QuestionEditor";
import { draftFromQuestion } from "../f2/teacher/questionAuthoring";
import {
  acceptCandidate,
  candidateContent,
  getJob,
  listCandidates,
  listJobs,
  patchCandidate,
  rejectCandidate,
  shortId,
} from "./client";
import type { AiCandidate, AiJob, CandidateDecisionInput } from "./client";
import { JobFailureAlert } from "./JobOutcome";
import {
  AiAlert,
  EmptyState,
  LoadingBlock,
  Note,
  SectionHeading,
  StatusLine,
  jobStatusLabel,
} from "./shared";

function toRecord(value: unknown): Record<string, unknown> {
  if (typeof value === "object" && value !== null && !Array.isArray(value)) {
    return value as Record<string, unknown>;
  }
  return {};
}

function text(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

function numberOr(value: unknown, fallback: number): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

const candidateStatusLabels: Record<string, string> = {
  proposed: "Propuesto",
  accepted: "Aceptado",
  rejected: "Rechazado",
};

const candidateStatusBadges: Record<string, string> = {
  proposed: "badge-info",
  accepted: "badge-success",
  rejected: "badge-error",
};

interface CandidateCheck {
  label: string;
  ok: boolean;
}

function candidateChecks(payload: Record<string, unknown>): CandidateCheck[] {
  const type = text(payload.type);
  const stem = text(payload.stem).trim();
  const points = text(payload.points);
  const pointsOk = /^\d+(?:\.\d{1,2})?$/.test(points) && Number(points) > 0;
  const answerKey = payload.answer_key;
  return [
    {
      label: "Tipo de pregunta",
      ok: QUESTION_TYPE_OPTIONS.some((option) => option.value === type),
    },
    { label: "Enunciado", ok: stem.length > 0 },
    { label: "Puntos", ok: pointsOk },
    {
      label: "Clave de respuestas",
      ok: typeof answerKey === "object" && answerKey !== null && !Array.isArray(answerKey),
    },
  ];
}

function draftFromCandidate(candidate: AiCandidate, fallbackSubjectId: string) {
  const payload = candidate.payload ?? {};
  const detail: QuestionDetail = {
    id: candidate.id,
    subject_id: text(payload.subject_id, fallbackSubjectId),
    type: text(payload.type, "single_choice"),
    stem: text(payload.stem),
    points: text(payload.points, "1.00"),
    bloom: text(payload.bloom, "remember"),
    difficulty: numberOr(payload.difficulty, 3),
    tags: Array.isArray(payload.tags)
      ? payload.tags.filter((tag): tag is string => typeof tag === "string")
      : [],
    version: 1,
    created_at: "",
    body: toRecord(payload.body),
    answer_key: toRecord(payload.answer_key),
  };
  return draftFromQuestion(detail);
}

export function CandidatesPanel({
  tenantId,
  subjects,
  focusJobId,
  canDecide,
}: {
  tenantId: string;
  subjects: Subject[];
  focusJobId: string | null;
  canDecide: boolean;
}) {
  const [jobs, setJobs] = useState<AiJob[]>([]);
  const [jobsLoading, setJobsLoading] = useState(true);
  const [jobsError, setJobsError] = useState<unknown>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const [selectedJobId, setSelectedJobId] = useState("");
  const [candidates, setCandidates] = useState<AiCandidate[]>([]);
  const [candidatesFor, setCandidatesFor] = useState("");
  const [candidatesError, setCandidatesError] = useState<unknown>(null);
  const [candidatesReloadKey, setCandidatesReloadKey] = useState(0);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [rationale, setRationale] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    listJobs(tenantId, { kind: "generate_items", limit: 50 }).then(
      (next) => {
        if (!active) return;
        setJobs(next);
        setJobsError(null);
        setJobsLoading(false);
        setSelectedJobId((current) => {
          if (current && next.some((job) => job.id === current)) return current;
          if (focusJobId && next.some((job) => job.id === focusJobId)) return focusJobId;
          return next.find((job) => job.status === "succeeded")?.id ?? next[0]?.id ?? "";
        });
      },
      (caught: unknown) => {
        if (!active) return;
        setJobsError(caught);
        setJobsLoading(false);
      },
    );
    return () => {
      active = false;
    };
  }, [tenantId, focusJobId, reloadKey]);

  useEffect(() => {
    if (!focusJobId) return;
    let active = true;
    getJob(tenantId, focusJobId).then(
      (job) => {
        if (!active) return;
        setJobs((current) =>
          current.some((entry) => entry.id === job.id) ? current : [job, ...current],
        );
      },
      () => {
        // The job list already reported the error; the detail is best effort.
      },
    );
    return () => {
      active = false;
    };
  }, [focusJobId, tenantId]);

  const activeJobId = selectedJobId || focusJobId || "";
  const selectedJob = jobs.find((job) => job.id === activeJobId) ?? null;

  useEffect(() => {
    if (!activeJobId) return;
    const job = jobs.find((entry) => entry.id === activeJobId);
    if (!job || job.status !== "succeeded") return;
    let active = true;
    listCandidates(tenantId, activeJobId).then(
      (next) => {
        if (!active) return;
        setCandidates(next);
        setCandidatesFor(activeJobId);
        setCandidatesError(null);
      },
      (caught: unknown) => {
        if (!active) return;
        setCandidatesError(caught);
        setCandidatesFor(activeJobId);
      },
    );
    return () => {
      active = false;
    };
  }, [tenantId, activeJobId, jobs, candidatesReloadKey]);

  const candidatesPending =
    selectedJob?.status === "succeeded" &&
    candidatesFor !== activeJobId &&
    !candidatesError;
  const visibleCandidates =
    selectedJob?.status === "succeeded" && candidatesFor === activeJobId ? candidates : [];

  const fallbackSubjectId = subjects[0]?.id ?? "";
  // The job view includes `request` only for the owning teacher. When it is
  // hidden (admin/director summary), accept without `subject_id` and let the
  // server use the job's stored subject.
  const jobSubjectId =
    typeof selectedJob?.request?.subject_id === "string"
      ? selectedJob.request.subject_id
      : "";
  const editingSubjectId = jobSubjectId || fallbackSubjectId;

  async function saveEdits(candidate: AiCandidate, payload: QuestionContentInput) {
    setError(null);
    setActionError(null);
    setNotice(null);
    setBusyId(candidate.id);
    try {
      const updated = await patchCandidate(
        tenantId,
        candidate.id,
        payload as unknown as Record<string, unknown>,
      );
      setCandidates((current) =>
        current.map((entry) =>
          entry.id === candidate.id
            ? {
                ...entry,
                ...updated,
                payload: updated.payload ?? candidateContent(payload as unknown as Record<string, unknown>),
              }
            : entry,
        ),
      );
      setEditingId(null);
      setNotice(
        `Cambios guardados en el candidato ${candidate.position}. Todavía no se publicó nada.`,
      );
    } catch (caught) {
      setError(caught);
    } finally {
      setBusyId(null);
    }
  }

  async function accept(candidate: AiCandidate) {
    setError(null);
    setActionError(null);
    setNotice(null);
    const reason = (rationale[candidate.id] ?? "").trim();
    if (!reason) {
      setActionError("Escribí un motivo para aceptar el candidato.");
      return;
    }
    setBusyId(candidate.id);
    try {
      // Only an edited candidate carries `payload`; an unchanged accept lets
      // the server keep `edited=false`. The subject is always top-level.
      const input: CandidateDecisionInput = {
        rationale: reason,
        subject_id: jobSubjectId || undefined,
      };
      if (candidate.edited) input.payload = toRecord(candidate.payload);
      const updated = await acceptCandidate(tenantId, candidate.id, input);
      setCandidates((current) =>
        current.map((entry) =>
          entry.id === candidate.id
            ? { ...entry, ...updated, status: "accepted", payload: updated.payload ?? entry.payload }
            : entry,
        ),
      );
      setNotice(
        `Candidato ${candidate.position} aceptado. Se creó la versión ${shortId(updated.question_version_id)} en el banco con el docente como autor; no se publicó ninguna evaluación.`,
      );
    } catch (caught) {
      setError(caught);
    } finally {
      setBusyId(null);
    }
  }

  async function reject(candidate: AiCandidate) {
    setError(null);
    setActionError(null);
    setNotice(null);
    const reason = (rationale[candidate.id] ?? "").trim();
    if (!reason) {
      setActionError("Escribí un motivo para rechazar el candidato.");
      return;
    }
    setBusyId(candidate.id);
    try {
      const updated = await rejectCandidate(tenantId, candidate.id, reason);
      setCandidates((current) =>
        current.map((entry) =>
          entry.id === candidate.id
            ? { ...entry, ...updated, status: "rejected", payload: updated.payload ?? entry.payload }
            : entry,
        ),
      );
      setNotice(`Candidato ${candidate.position} rechazado. El motivo quedó registrado.`);
    } catch (caught) {
      setError(caught);
    } finally {
      setBusyId(null);
    }
  }

  function renderJobState() {
    if (!selectedJob) return null;
    if (selectedJob.status === "failed") {
      return <JobFailureAlert code={selectedJob.error_code} />;
    }
    if (selectedJob.status === "cancelled") {
      return <Note>El trabajo fue cancelado. No hay candidatos para revisar.</Note>;
    }
    if (selectedJob.status !== "succeeded") {
      return (
        <Note>
          El trabajo está {jobStatusLabel(selectedJob.status).toLowerCase()}. Volvé cuando haya
          terminado para revisar los candidatos.
        </Note>
      );
    }
    return null;
  }

  return (
    <section aria-labelledby="ai-candidates-title" className="space-y-6">
      <SectionHeading id="ai-candidates-title" title="Revisar candidatos">
        Nada se publica hasta que aceptes. Aceptar crea una versión normal en el banco, con
        auditoría y el docente como autor; rechazar solo registra el motivo.
      </SectionHeading>

      {!canDecide ? (
        <Note>
          Solo el docente autor del trabajo puede aceptar o rechazar candidatos. Podés revisar el
          contenido y las validaciones, pero las decisiones quedan deshabilitadas para tu rol.
        </Note>
      ) : null}

      {jobsError ? (
        <AiAlert
          error={jobsError}
          onRetry={() => {
            setJobsLoading(true);
            setReloadKey((current) => current + 1);
          }}
        />
      ) : null}
      {jobsLoading ? <LoadingBlock label="Cargando trabajos de generación" /> : null}

      {!jobsLoading && !jobsError && jobs.length === 0 ? (
        <EmptyState>
          Todavía no hay trabajos de generación. Creá uno en la pestaña Generar ítems.
        </EmptyState>
      ) : null}

      {jobs.length > 0 ? (
        <div className="max-w-xl">
          <label htmlFor="ai-candidate-job" className="label">
            Trabajo de generación
          </label>
          <select
            id="ai-candidate-job"
            className="select min-h-11 w-full"
            value={activeJobId}
            onChange={(event) => {
              setSelectedJobId(event.target.value);
              setEditingId(null);
              setActionError(null);
              setError(null);
              setCandidatesError(null);
            }}
          >
            <option value="">Elegí un trabajo…</option>
            {jobs.map((job) => (
              <option key={job.id} value={job.id}>
                {`${job.id.slice(0, 8)} · ${jobStatusLabel(job.status)} · ${formatDateTime(job.created_at)}`}
              </option>
            ))}
          </select>
        </div>
      ) : null}

      {renderJobState()}

      {candidatesError ? (
        <AiAlert
          error={candidatesError}
          onRetry={() => {
            setCandidatesFor("");
            setCandidatesReloadKey((current) => current + 1);
          }}
        />
      ) : null}
      {candidatesPending ? <LoadingBlock label="Cargando candidatos" /> : null}

      {error ? <AiAlert error={error} /> : null}
      {actionError ? (
        <div role="alert" className="alert alert-error alert-soft">
          <p>{actionError}</p>
        </div>
      ) : null}
      {notice ? <StatusLine>{notice}</StatusLine> : null}

      {selectedJob?.status === "succeeded" &&
      !candidatesPending &&
      !candidatesError &&
      visibleCandidates.length === 0 ? (
        <EmptyState>El trabajo no produjo candidatos válidos. Revisá el error del trabajo.</EmptyState>
      ) : null}

      {visibleCandidates.length > 0 ? (
        <ol className="space-y-4">
          {visibleCandidates.map((candidate) => {
            const payload = toRecord(candidate.payload);
            const proposed = candidate.status === "proposed";
            const busy = busyId === candidate.id;
            const reason = (rationale[candidate.id] ?? "").trim();
            const statusLabel = candidateStatusLabels[candidate.status] ?? candidate.status;
            const statusBadge = candidateStatusBadges[candidate.status] ?? "badge-ghost";
            const replyId = `ai-rationale-${candidate.id}`;
            return (
              <li key={candidate.id} className="card border border-base-300 bg-base-100">
                <div className="card-body gap-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <h3 className="card-title text-base">Candidato {candidate.position}</h3>
                      <p className="text-sm text-base-content/70">
                        {questionTypeLabel(text(payload.type))} ·{" "}
                        {text(payload.points, "Sin puntos")} pts
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <span className={`badge whitespace-nowrap ${statusBadge}`}>
                        {statusLabel}
                      </span>
                      {candidate.edited ? (
                        <span className="badge badge-warning whitespace-nowrap">Editado</span>
                      ) : null}
                    </div>
                  </div>

                  <p className="whitespace-pre-wrap break-words">
                    {text(payload.stem) || "Sin enunciado."}
                  </p>

                  <ul
                    aria-label={`Validaciones del candidato ${candidate.position}`}
                    className="flex flex-wrap gap-2"
                  >
                    {candidateChecks(payload).map((check) => (
                      <li key={check.label}>
                        <span
                          className={`badge badge-sm whitespace-nowrap ${check.ok ? "badge-success" : "badge-error"}`}
                        >
                          {check.ok ? "✓" : "✗"} {check.label}
                        </span>
                      </li>
                    ))}
                  </ul>

                  {proposed && canDecide ? (
                    <div>
                      <label htmlFor={replyId} className="label">
                        Motivo para el candidato {candidate.position}
                      </label>
                      <input
                        id={replyId}
                        className="input min-h-11 w-full"
                        value={rationale[candidate.id] ?? ""}
                        maxLength={500}
                        onChange={(event) =>
                          setRationale((current) => ({
                            ...current,
                            [candidate.id]: event.target.value,
                          }))
                        }
                        aria-describedby={`${replyId}-hint`}
                      />
                      <p id={`${replyId}-hint`} className="label">
                        Obligatorio para aceptar o rechazar; queda registrado en la auditoría.
                      </p>
                    </div>
                  ) : null}

                  {candidate.rationale ? (
                    <p className="text-sm leading-relaxed text-base-content/70">
                      Motivo registrado: {candidate.rationale}
                    </p>
                  ) : null}

                  {candidate.decided_at ? (
                    <p className="text-sm leading-relaxed text-base-content/70">
                      Decidido: {formatDateTime(candidate.decided_at)}
                      {candidate.decided_by ? ` · por ${shortId(candidate.decided_by)}` : ""}
                    </p>
                  ) : null}

                  {candidate.status === "accepted" && candidate.question_version_id ? (
                    <p className="text-sm leading-relaxed text-base-content/70">
                      Versión creada: {shortId(candidate.question_version_id)} · Pregunta:{" "}
                      {shortId(candidate.question_id)}
                    </p>
                  ) : null}

                  {canDecide ? (
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        className="btn btn-outline min-h-11 motion-reduce:transition-none"
                        aria-label={`Editar el candidato ${candidate.position}`}
                        disabled={!proposed || busy}
                        onClick={() => setEditingId(candidate.id)}
                      >
                        Editar contenido
                      </button>
                      <button
                        type="button"
                        className="btn btn-primary min-h-11 motion-reduce:transition-none"
                        aria-label={`Aceptar el candidato ${candidate.position}`}
                        disabled={!proposed || busy || !reason}
                        onClick={() => void accept(candidate)}
                      >
                        {busy ? (
                          <span className="loading loading-spinner loading-sm" aria-hidden="true" />
                        ) : null}
                        Aceptar candidato
                      </button>
                      <button
                        type="button"
                        className="btn btn-outline btn-error min-h-11 motion-reduce:transition-none"
                        aria-label={`Rechazar el candidato ${candidate.position}`}
                        disabled={!proposed || busy || !reason}
                        onClick={() => void reject(candidate)}
                      >
                        Rechazar candidato
                      </button>
                    </div>
                  ) : null}

                  {editingId === candidate.id && proposed && canDecide ? (
                    <div className="rounded-box border border-base-300 p-4">
                      <QuestionEditor
                        key={candidate.id}
                        initial={draftFromCandidate(candidate, editingSubjectId)}
                        subjects={subjects}
                        lockedSubjectId={editingSubjectId}
                        submitLabel="Guardar cambios"
                        cancelLabel="Cerrar editor"
                        onCancel={() => setEditingId(null)}
                        onSubmit={async (input) => {
                          await saveEdits(candidate, input);
                        }}
                      />
                    </div>
                  ) : null}
                </div>
              </li>
            );
          })}
        </ol>
      ) : null}
    </section>
  );
}
