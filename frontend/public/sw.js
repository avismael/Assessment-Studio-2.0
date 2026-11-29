/*
 * F7 service worker: app shell only.
 *
 * Boundaries fixed by ADR-017 and the phase-7 task:
 * - `/api/*` and `/ws/*` are returned untouched: this worker never calls
 *   `respondWith`, never reads them and never stores them. Exam data, answer
 *   keys, credentials, PINs and NIE never enter Cache Storage.
 * - Only the app shell is precached: the three public routes, the manifest, the
 *   offline page and the versioned `/assets/*` bundle referenced by the built
 *   HTML. The shell list is rebuilt on `activate`, so a new build replaces the
 *   previous file names.
 * - Navigations are network-first: while the browser reports a connection the
 *   document is fetched natively, and only an offline navigation is answered
 *   from the shell cache with `offline.html` as fallback. There is no
 *   background auto-reload: `skipWaiting` only answers an explicit
 *   `SKIP_WAITING` message from the page, after the person chooses to reload.
 *
 * Plain JavaScript on purpose: `public/` is copied verbatim by Vite and this
 * file is never bundled or transpiled.
 */

const CACHE_PREFIX = "assessment-studio-";
const CACHE_VERSION = "v1";
const SHELL_CACHE = `${CACHE_PREFIX}shell-${CACHE_VERSION}`;
const STATIC_CACHE = `${CACHE_PREFIX}static-${CACHE_VERSION}`;
const OFFLINE_URL = "/offline.html";

/** Public routes that may be served offline. Nothing else is precached. */
const SHELL_ROUTES = ["/", "/app", "/app/estudiante", "/app/guia", "/manifest.webmanifest"];

/** Same-origin prefixes that are never intercepted. */
const UNTOUCHED_PREFIXES = ["/api/", "/ws/"];

/** Request headers that make a response private and must stay out of the cache. */
const PRIVATE_REQUEST_HEADERS = ["authorization"];

function isShellRoute(pathname) {
  return SHELL_ROUTES.includes(pathname) || pathname === OFFLINE_URL;
}

function isShellAsset(pathname) {
  return pathname.startsWith("/assets/") || pathname.startsWith("/icons/");
}

/** A response carrying private or exam data is never stored. */
function isPrivateResponse(response) {
  if (!response || !response.ok) return true;
  const cacheControl = response.headers.get("Cache-Control") || "";
  if (/no-store|private/i.test(cacheControl)) return true;
  return response.headers.has("X-Exam-Data") || response.headers.has("Set-Cookie");
}

/**
 * Reads the built HTML and returns the versioned asset URLs it references, so
 * the shell cache follows the current build instead of a hardcoded list.
 */
async function refreshShellAssets() {
  const cache = await caches.open(STATIC_CACHE);
  const documents = ["/", "/app"];
  const found = new Set();
  for (const documentPath of documents) {
    try {
      const response = await fetch(new Request(documentPath, { cache: "reload" }));
      if (!response.ok) continue;
      const html = await response.text();
      const pattern = /(?:src|href)="(\/assets\/[^"]+)"/g;
      let match = pattern.exec(html);
      while (match !== null) {
        found.add(match[1]);
        match = pattern.exec(html);
      }
    } catch {
      // A failed refresh keeps the assets already in the cache.
    }
  }
  await Promise.all(
    Array.from(found).map(async (assetPath) => {
      try {
        const existing = await cache.match(assetPath);
        if (existing) return;
        const response = await fetch(new Request(assetPath, { cache: "reload" }));
        if (!isPrivateResponse(response)) await cache.put(assetPath, response);
      } catch {
        // The next activation retries the missing asset.
      }
    }),
  );
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(SHELL_CACHE);
      await cache.addAll(
        [...SHELL_ROUTES, OFFLINE_URL].map((path) => new Request(path, { cache: "reload" })),
      );
      await refreshShellAssets();
    })(),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const keep = new Set([SHELL_CACHE, STATIC_CACHE]);
      const keys = await caches.keys();
      await Promise.all(
        keys
          .filter((key) => key.startsWith("assessment-studio-") && !keep.has(key))
          .map((key) => caches.delete(key)),
      );
      await refreshShellAssets();
      await self.clients.claim();
    })(),
  );
});

self.addEventListener("message", (event) => {
  // Only an explicit message from the page activates the waiting worker. The
  // page shows the update notice and reloads after the person confirms.
  if (event.data && event.data.type === "SKIP_WAITING") {
    self.skipWaiting();
  }
});

/**
 * Answers an offline navigation from the shell cache, falling back to the
 * offline page. Only called when the browser reports no connection, so an
 * online navigation is always fetched natively.
 */
async function offlineNavigation(request) {
  const url = new URL(request.url);
  const cached = await caches.match(url.pathname);
  if (cached && isShellRoute(url.pathname)) return cached;
  const offline = await caches.match(OFFLINE_URL);
  return offline || Response.error();
}

async function cacheFirst(request) {
  const cached = await caches.match(request);
  if (cached) return cached;
  try {
    const response = await fetch(request);
    if (!isPrivateResponse(response)) {
      const cache = await caches.open(STATIC_CACHE);
      await cache.put(request, response.clone());
    }
    return response;
  } catch {
    return Response.error();
  }
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  // API and WebSocket traffic is never cached, replaced or inspected.
  for (const prefix of UNTOUCHED_PREFIXES) {
    if (url.pathname.startsWith(prefix)) return;
  }
  for (const header of PRIVATE_REQUEST_HEADERS) {
    if (request.headers.has(header)) return;
  }

  if (request.mode === "navigate") {
    // Online documents are fetched natively: network-first, with nothing
    // substituted and no app traffic routed through this worker. Only a
    // navigation the browser already knows is offline is answered here, from
    // the precached shell or the offline page. Keeping the worker out of every
    // connected request also keeps devtools and automation transparent.
    if (self.navigator.onLine === false) {
      event.respondWith(offlineNavigation(request));
    }
    return;
  }

  if (isShellAsset(url.pathname)) {
    event.respondWith(cacheFirst(request));
  }
});
