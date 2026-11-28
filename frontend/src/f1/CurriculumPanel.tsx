import { useCallback, useEffect, useRef, useState } from "react";

import { listCurriculum, readCurriculum, updateCurriculumLabel } from "../api";
import type { CurriculumDetail, CurriculumVersion, Subject } from "../api";
import { errorParts } from "../demo";
import type { ErrorParts } from "../demo";
import { ApiErrorAlert, LoadingBlock, PanelNote, StatusNote } from "./shared";

export function CurriculumPanel({
  tenantId,
  subjects,
  canEditLabel,
}: {
  tenantId: string;
  subjects: Subject[];
  canEditLabel: boolean;
}) {
  const [versions, setVersions] = useState<CurriculumVersion[]>([]);
  const [versionsLoading, setVersionsLoading] = useState(true);
  const [versionsError, setVersionsError] = useState<unknown>(null);
  const [versionsRevision, setVersionsRevision] = useState(0);
  const [selectedVersionId, setSelectedVersionId] = useState("");
  const [detail, setDetail] = useState<CurriculumDetail | null>(null);
  const [detailError, setDetailError] = useState<unknown>(null);
  const [detailRevision, setDetailRevision] = useState(0);
  const [labelBusy, setLabelBusy] = useState(false);
  const [labelError, setLabelError] = useState<ErrorParts | null>(null);
  const [labelStatus, setLabelStatus] = useState<string | null>(null);
  const detailRequest = useRef(0);

  useEffect(() => {
    let active = true;
    listCurriculum(tenantId).then(
      (next) => {
        if (!active) return;
        setVersions(next);
        setVersionsError(null);
        setVersionsLoading(false);
        setSelectedVersionId((current) =>
          next.some((version) => version.id === current) ? current : (next[0]?.id ?? ""),
        );
      },
      (caught: unknown) => {
        if (!active) return;
        setVersionsError(caught);
        setVersionsLoading(false);
      },
    );
    return () => {
      active = false;
    };
  }, [tenantId, versionsRevision]);

  useEffect(() => {
    if (!selectedVersionId) return;
    const request = detailRequest.current + 1;
    detailRequest.current = request;
    let active = true;
    readCurriculum(tenantId, selectedVersionId).then(
      (next) => {
        if (!active || request !== detailRequest.current) return;
        setDetail(next);
        setDetailError(null);
      },
      (caught: unknown) => {
        if (!active || request !== detailRequest.current) return;
        setDetailError(caught);
      },
    );
    return () => {
      active = false;
    };
  }, [tenantId, selectedVersionId, detailRevision]);

  const reloadVersions = useCallback(() => {
    setVersionsLoading(true);
    setVersionsRevision((current) => current + 1);
  }, []);

  function reloadDetail() {
    setDetailError(null);
    setDetailRevision((current) => current + 1);
  }

  async function saveLabel(label: string) {
    if (!detail) return;
    setLabelBusy(true);
    setLabelError(null);
    setLabelStatus(null);
    try {
      const updated = await updateCurriculumLabel(tenantId, detail.id, label);
      setDetail((current) => (current ? { ...current, label: updated.label } : current));
      setVersions((current) =>
        current.map((version) =>
          version.id === updated.id ? { ...version, label: updated.label } : version,
        ),
      );
      setLabelStatus("Etiqueta guardada.");
    } catch (caught) {
      setLabelError(errorParts(caught));
    } finally {
      setLabelBusy(false);
    }
  }

  const unitCount = detail?.units.length ?? 0;
  const objectiveCount =
    detail?.units.reduce((total, unit) => total + unit.objectives.length, 0) ?? 0;
  const indicatorCount =
    detail?.units.reduce(
      (total, unit) =>
        total + unit.objectives.reduce((inner, objective) => inner + objective.indicators.length, 0),
      0,
    ) ?? 0;
  const subjectName = (id: string) =>
    subjects.find((subject) => subject.id === id)?.name ?? `Materia ${id.slice(0, 8)}…`;
  const detailMatches = detail?.id === selectedVersionId;

  return (
    <section aria-labelledby="curriculum-title" className="space-y-6">
      <div>
        <h2 id="curriculum-title" className="text-2xl font-bold tracking-tight">
          Currículo
        </h2>
        <p className="mt-2 max-w-prose text-sm leading-relaxed text-base-content/70">
          Consultá una versión del currículo con sus unidades, objetivos e indicadores.
        </p>
      </div>

      <PanelNote>
        {canEditLabel
          ? "La etiqueta de la versión se puede editar acá. Las altas y ediciones de unidades, objetivos e indicadores están disponibles en la API para administración."
          : "Esta vista es de solo lectura. La API permite a administración crear y editar versiones, unidades, objetivos e indicadores."}
      </PanelNote>

      {versionsLoading ? (
        <LoadingBlock label="Cargando versiones del currículo" />
      ) : versionsError ? (
        <ApiErrorAlert error={versionsError} onRetry={reloadVersions} />
      ) : versions.length === 0 ? (
        <div className="alert">
          <p>No hay versiones de currículo cargadas en esta institución.</p>
        </div>
      ) : (
        <>
          <div className="w-full sm:max-w-md">
            <label htmlFor="curriculum-version" className="label">
              Versión
            </label>
            <select
              id="curriculum-version"
              className="select min-h-11 w-full"
              value={selectedVersionId}
              onChange={(event) => {
                setDetailError(null);
                setSelectedVersionId(event.target.value);
              }}
            >
              {versions.map((version) => (
                <option key={version.id} value={version.id}>
                  {version.label} (v{version.version})
                </option>
              ))}
            </select>
          </div>

          {detailError ? (
            <ApiErrorAlert error={detailError} onRetry={reloadDetail} />
          ) : !detailMatches || !detail ? (
            <LoadingBlock label="Cargando la versión del currículo" />
          ) : (
            <div className="space-y-6">
              <div className="card border border-base-300 bg-base-100">
                <div className="card-body gap-4">
                  <div>
                    <span className="badge badge-outline">v{detail.version}</span>
                    <h3 className="mt-2 text-xl font-bold">{detail.label}</h3>
                    <p className="text-sm text-base-content/70">
                      {subjectName(detail.subject_id)}
                    </p>
                  </div>
                  <div className="stats stats-vertical w-full border border-base-300 sm:stats-horizontal">
                    <div className="stat">
                      <div className="stat-title">Unidades</div>
                      <div className="stat-value text-2xl">{unitCount}</div>
                    </div>
                    <div className="stat">
                      <div className="stat-title">Objetivos</div>
                      <div className="stat-value text-2xl">{objectiveCount}</div>
                    </div>
                    <div className="stat">
                      <div className="stat-title">Indicadores</div>
                      <div className="stat-value text-2xl">{indicatorCount}</div>
                    </div>
                  </div>

                  {canEditLabel ? (
                    <div className="border-t border-base-300 pt-4">
                      <form
                        key={detail.label}
                        onSubmit={(event) => {
                          event.preventDefault();
                          const value = String(
                            new FormData(event.currentTarget).get("label") ?? "",
                          ).trim();
                          if (!value) {
                            setLabelError({
                              code: null,
                              message: "La etiqueta no puede quedar vacía.",
                            });
                            return;
                          }
                          if (value === detail.label) {
                            setLabelStatus("La etiqueta no cambió.");
                            return;
                          }
                          void saveLabel(value);
                        }}
                      >
                        <fieldset className="fieldset gap-3">
                          <legend className="fieldset-legend">Editar etiqueta</legend>
                          <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
                            <div className="w-full">
                              <label htmlFor="curriculum-label" className="label">
                                Etiqueta de la versión
                              </label>
                              <input
                                id="curriculum-label"
                                name="label"
                                type="text"
                                maxLength={100}
                                className="input min-h-11 w-full"
                                defaultValue={detail.label}
                              />
                            </div>
                            <button
                              type="submit"
                              className="btn min-h-11 motion-reduce:transition-none"
                              disabled={labelBusy}
                            >
                              {labelBusy ? (
                                <span
                                  className="loading loading-spinner loading-sm"
                                  aria-hidden="true"
                                />
                              ) : null}
                              Guardar etiqueta
                            </button>
                          </div>
                        </fieldset>
                      </form>
                      {labelError ? <ApiErrorAlert error={labelError} /> : null}
                      {labelStatus ? <StatusNote>{labelStatus}</StatusNote> : null}
                    </div>
                  ) : null}
                </div>
              </div>

              <div>
                <h3 className="text-lg font-semibold">Unidades</h3>
                {detail.units.length === 0 ? (
                  <div className="alert mt-3">
                    <p>Esta versión no tiene unidades cargadas.</p>
                  </div>
                ) : (
                  <ol className="mt-3 space-y-4">
                    {[...detail.units]
                      .sort((left, right) => left.position - right.position)
                      .map((unit) => (
                        <li key={unit.id}>
                          <article className="card border border-base-300 bg-base-100">
                            <div className="card-body gap-4">
                              <h4 className="card-title text-base">
                                <span className="badge badge-outline font-mono">{unit.code}</span>
                                {unit.name}
                              </h4>
                              {unit.objectives.length === 0 ? (
                                <p className="text-sm text-base-content/70">
                                  Sin objetivos cargados.
                                </p>
                              ) : (
                                <ol className="list-decimal space-y-4 ps-6">
                                  {[...unit.objectives]
                                    .sort((left, right) => left.position - right.position)
                                    .map((objective) => (
                                      <li key={objective.id}>
                                        <p>{objective.statement}</p>
                                        {objective.indicators.length > 0 ? (
                                          <ul className="mt-2 list-disc space-y-1 ps-6 text-sm text-base-content/80">
                                            {[...objective.indicators]
                                              .sort((left, right) => left.position - right.position)
                                              .map((indicator) => (
                                                <li key={indicator.id}>{indicator.statement}</li>
                                              ))}
                                          </ul>
                                        ) : null}
                                      </li>
                                    ))}
                                </ol>
                              )}
                            </div>
                          </article>
                        </li>
                      ))}
                  </ol>
                )}
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}
