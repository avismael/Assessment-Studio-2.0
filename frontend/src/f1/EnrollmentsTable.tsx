import type { Accommodation, Enrollment } from "../api";
import { fullName } from "../demo";

export function EnrollmentsTable({
  enrollments,
  canEdit,
  busyStudentId,
  onSave,
}: {
  enrollments: Enrollment[];
  canEdit: boolean;
  busyStudentId: string | null;
  onSave: (enrollment: Enrollment, accommodation: Accommodation) => Promise<void>;
}) {
  if (enrollments.length === 0) {
    return (
      <div className="alert">
        <p>No hay estudiantes inscritos en este grupo.</p>
      </div>
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="table">
        <caption className="sr-only">Nómina del grupo y adecuaciones</caption>
        <thead>
          <tr>
            <th scope="col">NIE</th>
            <th scope="col">Estudiante</th>
            <th scope="col">Tiempo extra</th>
            <th scope="col">Lectura en voz alta</th>
            {canEdit ? <th scope="col">Acción</th> : null}
          </tr>
        </thead>
        <tbody>
          {enrollments.map((enrollment) => {
            const name = fullName(enrollment);
            const busy = busyStudentId === enrollment.student_id;
            return (
              <tr
                key={`${enrollment.student_id}:${enrollment.accommodation.extra_time_percent}:${String(enrollment.accommodation.read_aloud)}`}
              >
                <td className="font-mono text-sm whitespace-nowrap">{enrollment.external_id}</td>
                <td className="whitespace-nowrap">{name}</td>
                <td>
                  {canEdit ? (
                    <input
                      type="number"
                      min={0}
                      max={100}
                      step={1}
                      required
                      inputMode="numeric"
                      form={`accommodation-${enrollment.student_id}`}
                      name="extra_time_percent"
                      aria-label={`Tiempo extra (%) ${name}`}
                      className="input min-h-11 w-24"
                      defaultValue={enrollment.accommodation.extra_time_percent}
                    />
                  ) : (
                    <span className="whitespace-nowrap">
                      {enrollment.accommodation.extra_time_percent} %
                    </span>
                  )}
                </td>
                <td>
                  {canEdit ? (
                    <label className="label min-h-11 min-w-11 cursor-pointer justify-start gap-2">
                      <input
                        type="checkbox"
                        form={`accommodation-${enrollment.student_id}`}
                        name="read_aloud"
                        className="checkbox"
                        aria-label={`Lectura en voz alta ${name}`}
                        defaultChecked={enrollment.accommodation.read_aloud}
                      />
                      <span className="text-sm">Lectura en voz alta</span>
                    </label>
                  ) : (
                    <span>{enrollment.accommodation.read_aloud ? "Sí" : "No"}</span>
                  )}
                </td>
                {canEdit ? (
                  <td>
                    <form
                      id={`accommodation-${enrollment.student_id}`}
                      onSubmit={(event) => {
                        event.preventDefault();
                        const data = new FormData(event.currentTarget);
                        const raw = Number(data.get("extra_time_percent"));
                        const percent = Number.isFinite(raw) ? raw : 0;
                        void onSave(enrollment, {
                          extra_time_percent: Math.max(0, Math.min(100, Math.round(percent))),
                          read_aloud: data.get("read_aloud") === "on",
                        });
                      }}
                    >
                      <button
                        type="submit"
                        className="btn btn-sm min-h-11 motion-reduce:transition-none"
                        aria-label={`Guardar adecuación de ${name}`}
                        disabled={busy}
                      >
                        {busy ? (
                          <span className="loading loading-spinner loading-xs" aria-hidden="true" />
                        ) : null}
                        Guardar
                      </button>
                    </form>
                  </td>
                ) : null}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
