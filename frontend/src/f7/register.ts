/**
 * Service-worker registration for the production build only.
 *
 * `main.tsx` calls `registerServiceWorker()` behind `import.meta.env.PROD`; the
 * dev server never registers it, so HMR reloads do not fight a cache.
 *
 * Update policy: the worker is never activated or reloaded automatically. The
 * page shows a notice and the person chooses when to reload, so an in-progress
 * attempt is never interrupted by a background activation.
 */

export const SERVICE_WORKER_URL = "/sw.js";
export const SW_UPDATE_EVENT = "assessment-studio:sw-update";

export interface SwUpdateDetail {
  registration: ServiceWorkerRegistration;
}

let registrationPromise: Promise<ServiceWorkerRegistration | null> | null = null;

function announceUpdate(registration: ServiceWorkerRegistration): void {
  window.dispatchEvent(
    new CustomEvent<SwUpdateDetail>(SW_UPDATE_EVENT, { detail: { registration } }),
  );
}

function watchRegistration(registration: ServiceWorkerRegistration): void {
  // A worker that finished installing before this page loaded is already waiting.
  if (registration.waiting && navigator.serviceWorker.controller) {
    announceUpdate(registration);
  }
  registration.addEventListener("updatefound", () => {
    const installing = registration.installing;
    if (!installing) return;
    installing.addEventListener("statechange", () => {
      if (installing.state === "installed" && navigator.serviceWorker.controller) {
        announceUpdate(registration);
      }
    });
  });
}

export function registerServiceWorker(): Promise<ServiceWorkerRegistration | null> {
  if (!("serviceWorker" in navigator)) return Promise.resolve(null);
  if (registrationPromise) return registrationPromise;
  registrationPromise = navigator.serviceWorker
    .register(SERVICE_WORKER_URL, { scope: "/" })
    .then((registration) => {
      watchRegistration(registration);
      return registration;
    })
    .catch(() => null);
  return registrationPromise;
}

/**
 * Activates the waiting worker and reloads once it controls the page. It only
 * runs after the person presses the update button: nothing here reloads a page
 * on its own, and an active attempt is never interrupted automatically.
 */
export function applyServiceWorkerUpdate(registration: ServiceWorkerRegistration | null): void {
  const waiting = registration?.waiting;
  if (!registration || !waiting) return;
  navigator.serviceWorker.addEventListener("controllerchange", () => window.location.reload(), {
    once: true,
  });
  waiting.postMessage({ type: "SKIP_WAITING" });
}
