/**
 * PWA affordances rendered once by the app entry: the update notice and the
 * install entry point.
 *
 * The install button uses `beforeinstallprompt` when the browser offers it. When
 * it does not (Safari, Firefox, or a browser that already decided the app is not
 * installable) the same summary explains the manual install path instead of
 * hiding the feature. The update notice never reloads by itself.
 */

import { useEffect, useState } from "react";

import { applyServiceWorkerUpdate } from "./register";
import type { SwUpdateDetail } from "./register";
import { SW_UPDATE_EVENT } from "./register";

interface InstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

function useInstallPrompt(): { available: boolean; install: () => Promise<void> } {
  const [event, setEvent] = useState<InstallPromptEvent | null>(null);

  useEffect(() => {
    function handlePrompt(promptEvent: Event) {
      promptEvent.preventDefault();
      setEvent(promptEvent as InstallPromptEvent);
    }
    function handleInstalled() {
      setEvent(null);
    }
    window.addEventListener("beforeinstallprompt", handlePrompt);
    window.addEventListener("appinstalled", handleInstalled);
    return () => {
      window.removeEventListener("beforeinstallprompt", handlePrompt);
      window.removeEventListener("appinstalled", handleInstalled);
    };
  }, []);

  return {
    available: event !== null,
    install: async () => {
      if (!event) return;
      await event.prompt();
      await event.userChoice;
      setEvent(null);
    },
  };
}

function useUpdateReady(): ServiceWorkerRegistration | null {
  const [registration, setRegistration] = useState<ServiceWorkerRegistration | null>(null);

  useEffect(() => {
    function handleUpdate(event: Event) {
      const detail = (event as CustomEvent<SwUpdateDetail>).detail;
      if (detail?.registration) setRegistration(detail.registration);
    }
    window.addEventListener(SW_UPDATE_EVENT, handleUpdate);
    return () => window.removeEventListener(SW_UPDATE_EVENT, handleUpdate);
  }, []);

  return registration;
}

export function PwaStatus() {
  const install = useInstallPrompt();
  const update = useUpdateReady();

  return (
    <footer className="mx-auto max-w-6xl px-4 pb-10 sm:px-8">
      {update ? (
        <div role="status" aria-live="polite" className="alert alert-info alert-soft mb-4">
          <div className="min-w-0">
            <p className="font-semibold">Hay una versión nueva de la aplicación.</p>
            <p className="text-sm leading-relaxed">
              La recarga no se hace sola: actualizá cuando no tengas una evaluación en curso. Las
              respuestas guardadas en este dispositivo no se pierden.
            </p>
          </div>
          <button
            type="button"
            className="btn btn-sm min-h-11 motion-reduce:transition-none"
            onClick={() => applyServiceWorkerUpdate(update)}
          >
            Actualizar ahora
          </button>
        </div>
      ) : null}

      <details className="rounded-box border border-base-300 bg-base-100 px-4 py-1 text-sm">
        <summary className="min-h-11 cursor-pointer content-center font-medium">
          Instalar aplicación
        </summary>
        <div className="space-y-3 pb-4 pt-1 leading-relaxed">
          {install.available ? (
            <button
              type="button"
              className="btn btn-sm btn-primary min-h-11 motion-reduce:transition-none"
              onClick={() => void install.install()}
            >
              Instalar ahora
            </button>
          ) : null}
          <p>
            Este navegador no ofrece la instalación automática. Podés instalarla desde su menú con
            «Instalar aplicación» o «Agregar a la pantalla de inicio».
          </p>
          <p>
            La aplicación instalada guarda el inicio y el panel para abrirlos sin conexión. Las
            respuestas de una evaluación se siguen guardando en este dispositivo y se sincronizan
            cuando vuelve la conexión; el servidor decide el plazo.
          </p>
        </div>
      </details>
    </footer>
  );
}
