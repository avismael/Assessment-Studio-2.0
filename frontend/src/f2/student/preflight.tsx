/**
 * Optional capability preflight for the student portal.
 *
 * It only reads what the browser already exposes. It never asks for a camera or
 * microphone permission, never opens a media stream and never blocks the
 * attempt: a missing capability is answered with an equivalent alternative.
 * The signals it reports are technical and unconfirmed, never a sanction.
 */

import { useId, useState } from "react";

export interface CapabilityCheck {
  id: string;
  label: string;
  detail: string;
  available: boolean | null;
}

function hasFullscreen(): boolean {
  return typeof document.documentElement?.requestFullscreen === "function";
}

function hasCameraApi(): boolean {
  const media = navigator.mediaDevices;
  return Boolean(media && typeof media.getUserMedia === "function");
}

function hasIndexedDb(): boolean {
  try {
    return typeof indexedDB !== "undefined";
  } catch {
    return false;
  }
}

export function runCapabilityChecks(): CapabilityCheck[] {
  const online = navigator.onLine;
  return [
    {
      id: "connection",
      label: "Conexión con el servidor",
      available: online,
      detail: online
        ? "El navegador informa que hay red. Cada guardado confirma la conexión real."
        : "El navegador informa que no hay red. Tus respuestas se guardan en este dispositivo y se envían al reconectar.",
    },
    {
      id: "storage",
      label: "Almacenamiento en este dispositivo",
      available: hasIndexedDb(),
      detail: hasIndexedDb()
        ? "Las respuestas pendientes quedan aquí hasta que el servidor las confirma."
        : "Sin almacenamiento local, respondé con una conexión estable: no habrá respaldo en el equipo.",
    },
    {
      id: "fullscreen",
      label: "Pantalla completa",
      available: hasFullscreen(),
      detail: hasFullscreen()
        ? "Podés usar pantalla completa si te ayuda a concentrarte. No es obligatoria."
        : "Este navegador no ofrece pantalla completa. La evaluación funciona igual.",
    },
    {
      id: "camera",
      label: "Cámara (no se usa)",
      available: hasCameraApi(),
      detail:
        "Esta evaluación no enciende la cámara ni envía imágenes: no se solicita permiso y no hay biometría.",
    },
  ];
}

function availabilityText(available: boolean | null): string {
  if (available === null) return "Sin dato";
  return available ? "Disponible" : "No disponible";
}

function availabilityBadge(available: boolean | null): string {
  if (available === null) return "badge-ghost";
  return available ? "badge-success" : "badge-warning";
}

export function CapabilityPreflight() {
  const [checks, setChecks] = useState<CapabilityCheck[]>(() => runCapabilityChecks());
  const headingId = useId();
  const listId = useId();

  return (
    <section
      aria-labelledby={headingId}
      className="card border border-base-300 bg-base-100"
    >
      <div className="card-body gap-4">
        <div className="space-y-1">
          <h2 id={headingId} className="card-title text-lg">
            Revisión rápida del dispositivo (opcional)
          </h2>
          <p className="text-sm leading-relaxed">
            Podés revisar tu equipo antes de empezar. No bloquea la evaluación: podés comenzar
            igual con o sin esta revisión.
          </p>
        </div>

        <ul
          id={listId}
          aria-label="Capacidades del dispositivo"
          className="divide-y divide-base-300"
        >
          {checks.map((check) => (
            <li
              key={check.id}
              className="flex flex-wrap items-start justify-between gap-2 py-3 first:pt-0 last:pb-0"
            >
              <div className="min-w-0 flex-1">
                <p className="font-semibold">{check.label}</p>
                <p className="text-sm leading-relaxed">{check.detail}</p>
              </div>
              <span className={`badge ${availabilityBadge(check.available)} shrink-0`}>
                {availabilityText(check.available)}
              </span>
            </li>
          ))}
        </ul>

        <div className="space-y-2 border-t border-base-300 pt-4 text-sm leading-relaxed">
          <p>
            Las señales son técnicas y no confirman nada por sí solas: una caída de red, un cambio
            de pestaña o salir de pantalla completa no son fraude y no generan sanciones.
          </p>
          <p>
            Si alguna capacidad no está disponible, tu docente puede darte una alternativa
            equivalente, por ejemplo responder en otro equipo o con acompañamiento.
          </p>
        </div>

        <div>
          <button
            type="button"
            className="btn btn-ghost min-h-11 motion-reduce:transition-none"
            onClick={() => setChecks(runCapabilityChecks())}
          >
            Volver a revisar
          </button>
        </div>
      </div>
    </section>
  );
}
