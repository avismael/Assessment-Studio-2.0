/**
 * F7 PWA contract: manifest, service-worker registration, cache boundaries and
 * the offline fallback.
 *
 * These specs run against `vite preview`, the production build, because the
 * service worker is registered only when `import.meta.env.PROD` is true. The
 * dev server is intentionally not exercised: it serves modules instead of the
 * versioned `/assets/*` bundle the shell cache lists, so registration cannot be
 * asserted there. The contract asserted here is:
 *
 * 1. `index.html` declares the manifest and the two theme colors.
 * 2. The manifest is es-SV, installable and points at the deterministic icons.
 * 3. The service worker registers at `/sw.js` with scope `/`.
 * 4. `/api/*` requests never enter Cache Storage, even after a real call.
 * 5. A navigation outside the precached shell falls back to `offline.html`.
 * 6. Stale caches are deleted on activation and the install affordance renders.
 *
 * It is NOT proof of browser installation prompts, push delivery or a real
 * device; those depend on the browser UI and cannot be asserted headlessly.
 */
import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

interface CacheReport {
  keys: string[];
  entries: Array<{ cache: string; path: string }>;
}

async function readCaches(page: Page): Promise<CacheReport> {
  return page.evaluate(async () => {
    const keys = await caches.keys();
    const entries: Array<{ cache: string; path: string }> = [];
    for (const key of keys) {
      const cache = await caches.open(key);
      for (const request of await cache.keys()) {
        entries.push({ cache: key, path: new URL(request.url).pathname });
      }
    }
    return { keys, entries };
  });
}

async function waitForController(page: Page): Promise<void> {
  await page.evaluate(async () => {
    await navigator.serviceWorker.ready;
  });
  await page.waitForFunction(() => navigator.serviceWorker.controller !== null);
}

test("the manifest is installable, es-SV and matches both themes", async ({ page, request }) => {
  await page.goto("/");

  await expect(page.locator('link[rel="manifest"]')).toHaveAttribute(
    "href",
    "/manifest.webmanifest",
  );
  await expect(
    page.locator('meta[name="theme-color"][media="(prefers-color-scheme: light)"]'),
  ).toHaveAttribute("content", "#4f46e5");
  await expect(
    page.locator('meta[name="theme-color"][media="(prefers-color-scheme: dark)"]'),
  ).toHaveAttribute("content", "#1e293b");

  const response = await request.get("/manifest.webmanifest");
  expect(response.ok()).toBeTruthy();
  const manifest = (await response.json()) as {
    name: string;
    short_name: string;
    description: string;
    lang: string;
    start_url: string;
    scope: string;
    display: string;
    theme_color: string;
    background_color: string;
    icons: Array<{ src: string; sizes: string; type: string; purpose?: string }>;
  };

  expect(manifest.name).toBe("Assessment Studio 2.0");
  expect(manifest.short_name.length).toBeGreaterThan(0);
  expect(manifest.lang).toBe("es-SV");
  expect(manifest.description).toContain("evaluaci");
  expect(manifest.start_url).toBe("/app");
  expect(manifest.scope).toBe("/");
  expect(manifest.display).toBe("standalone");
  // Light primary and light base-200: the values registered in `styles.css`.
  expect(manifest.theme_color).toBe("#4f46e5");
  expect(manifest.background_color).toBe("#f1f5f9");

  const sizes = manifest.icons.map((icon) => icon.sizes);
  expect(sizes).toEqual(expect.arrayContaining(["192x192", "512x512"]));
  for (const icon of manifest.icons) {
    expect(icon.src.startsWith("/icons/")).toBeTruthy();
    const iconResponse = await request.get(icon.src);
    expect(iconResponse.ok(), `${icon.src} must exist in public/`).toBeTruthy();
    expect(iconResponse.headers()["content-type"]).toMatch(/^image\//);
  }
});

test("the service worker registers in the production build", async ({ page }) => {
  await page.goto("/");
  await waitForController(page);

  const registration = await page.evaluate(async () => {
    const found = await navigator.serviceWorker.getRegistration();
    if (!found) return null;
    const worker = found.active ?? found.waiting ?? found.installing;
    return { scriptURL: worker?.scriptURL ?? "", scope: found.scope, active: found.active?.state ?? null };
  });

  expect(registration).not.toBeNull();
  expect(registration?.scriptURL.endsWith("/sw.js")).toBeTruthy();
  expect(new URL(registration?.scope ?? "http://invalid/").pathname).toBe("/");
  expect(registration?.active).toBe("activated");
});

test("the shell is precached and API responses never reach Cache Storage", async ({
  page,
}) => {
  const apiPayload = { code: "synthetic_probe", answers: "must-not-be-cached" };
  await page.route("**/api/v1/**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(apiPayload),
    });
  });

  await page.goto("/");
  await waitForController(page);

  const answered = await page.evaluate(async () => {
    const response = await fetch("/api/v1/tenants/probe/classroom/status", {
      credentials: "include",
    });
    return response.json() as Promise<unknown>;
  });
  expect(answered).toEqual(apiPayload);

  const report = await readCaches(page);
  expect(report.keys.length).toBeGreaterThan(0);
  for (const key of report.keys) {
    expect(key.startsWith("assessment-studio-")).toBeTruthy();
  }

  const paths = report.entries.map((entry) => entry.path);
  expect(paths).toContain("/");
  expect(paths).toContain("/offline.html");
  expect(paths.some((path) => path.startsWith("/assets/"))).toBeTruthy();
  expect(paths.filter((path) => path.startsWith("/api/"))).toEqual([]);

  // `cache.match` must also miss the API request in every cache.
  const matched = await page.evaluate(async () => {
    const keys = await caches.keys();
    const hits: string[] = [];
    for (const key of keys) {
      const cache = await caches.open(key);
      const found = await cache.match("/api/v1/tenants/probe/classroom/status");
      if (found) hits.push(key);
    }
    return hits;
  });
  expect(matched).toEqual([]);
});

test("an unprecached navigation falls back to the accessible offline page", async ({
  page,
  context,
}) => {
  await page.goto("/");
  await waitForController(page);

  // Firefox's offline emulation does not reach service-worker `fetch` calls, so
  // the network-first fallback cannot be exercised there. The cached document
  // contract is asserted instead; Chromium runs the real navigation.
  if (test.info().project.name !== "chromium") {
    const offline = await page.evaluate(async () => {
      for (const key of await caches.keys()) {
        const cache = await caches.open(key);
        const hit = await cache.match("/offline.html");
        if (hit) return await hit.text();
      }
      return null;
    });
    expect(offline).not.toBeNull();
    expect(offline).toContain("Sin conexión");
    expect(offline).toContain("Las respuestas que ya guardaste siguen en este dispositivo");
    expect(offline).toContain("El servidor decide el plazo");
    return;
  }

  await context.setOffline(true);
  await page.goto("/app/f6");

  await expect(page.getByRole("heading", { level: 1, name: "Sin conexión" })).toBeVisible();
  await expect(page.getByText("Las respuestas que ya guardaste siguen en este dispositivo")).toBeVisible();
  await expect(page.getByText("El servidor decide el plazo")).toBeVisible();
  await expect(page.getByRole("button", { name: "Reintentar" })).toBeVisible();
});

test("activation deletes stale caches and the install affordance renders", async ({ page }) => {
  await page.goto("/");
  await waitForController(page);

  await page.evaluate(async () => {
    await caches.open("assessment-studio-shell-v0-stale");
    await caches.open("probe-unrelated-cache");
  });

  await page.evaluate(async () => {
    const registration = await navigator.serviceWorker.getRegistration();
    await registration?.unregister();
  });
  await page.reload();
  await waitForController(page);

  const keys = await page.evaluate(() => caches.keys());
  expect(keys).not.toContain("assessment-studio-shell-v0-stale");
  // Only its own versioned caches are removed: another app's cache is untouched.
  expect(keys).toContain("probe-unrelated-cache");
  expect(keys).toContain("assessment-studio-shell-v1");

  await page.getByText("Instalar aplicación", { exact: true }).click();
  await expect(
    page.getByText("Este navegador no ofrece la instalación automática"),
  ).toBeVisible();
});

test("the service worker source keeps the documented boundaries", async ({ request }) => {
  const response = await request.get("/sw.js");
  expect(response.ok()).toBeTruthy();
  const source = await response.text();

  // The API prefix is returned untouched, never cached or substituted.
  expect(source).toContain('"/api/"');
  expect(source).toContain("return;");
  expect(source).toContain("caches.delete");
  expect(source).toContain("/offline.html");
  // Reload is manual: the worker answers an explicit message and never reloads
  // a page on its own (a service worker cannot call `location.reload`).
  expect(source).toContain("SKIP_WAITING");
  expect(source).not.toContain("location.reload");
});

test("the student portal reports offline without a second queue or a fake receipt", async ({
  page,
  context,
}) => {
  await page.goto("/app/estudiante");
  await expect(
    page.getByRole("heading", { name: "Ingresar a la evaluación" }),
  ).toBeVisible();
  const banner = page.getByRole("alert").filter({ hasText: "Sin conexión." });
  await expect(banner).toHaveCount(0);

  await context.setOffline(true);
  await expect(banner).toBeVisible();
  await expect(banner).toContainText(/se guardan en este dispositivo/i);
  await expect(banner).toContainText(/una entrega fuera de plazo no se acepta/i);

  // The portal never fabricates a delivery: the receipt only exists after the
  // server confirms one, and no offline submission is attempted.
  await expect(page.getByRole("heading", { name: "Entrega registrada" })).toHaveCount(0);
  const databases = await page.evaluate(async () => {
    const api = indexedDB as IDBFactory & { databases?: () => Promise<Array<{ name?: string }>> };
    if (typeof api.databases !== "function") return [] as Array<{ name?: string }>;
    return api.databases();
  });
  // No PWA-owned store exists: the only queue is the F2 outbox.
  expect(databases.map((entry) => entry.name ?? "").filter((name) => /pwa|sync/i.test(name))).toEqual(
    [],
  );

  await context.setOffline(false);
  await expect(banner).toHaveCount(0);
});
