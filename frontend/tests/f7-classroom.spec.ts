/**
 * F7 Classroom panel contract: disabled adapter, server-side preview → confirm,
 * T12 and the manual export alternative.
 *
 * The panel is mounted at `/app/f7`. Every API shape is intercepted with
 * `page.route` and mirrors `backend/app/integrations/classroom/api.py`:
 * `GET status` → `{configured, provider, reason}`; `POST publish` returns a
 * preview job (`job_id`, `status: "preview"`, `course`, `task`, `assignment`,
 * `alternative`, `expires_in_seconds`); `POST publish/{job_id}/confirm` returns
 * `status: "published"` with `reference` and `published_at`.
 *
 * No OAuth call, token or external request is involved. The spec verifies:
 *
 * 1. A disabled adapter explains that publishing needs project credentials and
 *    institutional authorization, and offers the manual export path.
 * 2. When configured, the preview is prepared by the server, shows the resolved
 *    ids and only publishes after an explicit confirmation that sends the job id.
 * 3. `task_not_owned` renders the T12 error with the manual export alternative.
 * 4. `permission_denied` renders the role message.
 * 5. No token is written to localStorage or sessionStorage.
 *
 * It does NOT prove Google authorization or real draft-grade delivery: the
 * adapter ships disabled and unmeasured.
 */
import { expect, test } from "@playwright/test";
import type { Page, Route } from "@playwright/test";

const tenant = "00000000-0000-4000-8000-000000000001";
const csrf = "f7-classroom-ui-contract-csrf-not-a-real-secret";
const userId = "70000000-0000-4000-8000-000000000001";
const assignmentId = "d0000000-0000-4000-8000-000000000001";
const jobId = "c0000000-0000-4000-8000-000000000001";

const session = {
  user_id: userId,
  tenant_id: tenant,
  roles: ["admin"],
  csrf_token: csrf,
};

const assignment = {
  id: assignmentId,
  group_id: "e0000000-0000-4000-8000-000000000001",
  exam_version_id: "f0000000-0000-4000-8000-000000000001",
  version: 1,
  code: "COD-7A",
  starts_at: "2026-11-28T08:00:00Z",
  ends_at: "2026-11-28T12:00:00Z",
  duration_seconds: 3600,
  max_attempts: 2,
  policy: { order: "fixed", feedback: "score" },
  created_at: "2026-11-27T10:00:00Z",
};

const previewBody = {
  job_id: jobId,
  status: "preview",
  provider: "synthetic",
  course: { id: "course-math-7a", name: "Matemática 7A", state: "ACTIVE" },
  task: { id: "task-own-1", title: "Diagnóstico sintético" },
  assignment: { id: assignmentId, code: "COD-7A" },
  alternative: "manual_export",
  expires_in_seconds: 900,
  confirm: `/api/v1/tenants/${tenant}/classroom/publish/${jobId}/confirm`,
};

const publishedBody = {
  job_id: jobId,
  status: "published",
  provider: "synthetic",
  course: previewBody.course,
  task: previewBody.task,
  assignment: previewBody.assignment,
  alternative: "manual_export",
  reference: "synthetic:publish:course-math-7a:COD-7A · Matemática 7A",
  published_at: "2026-11-28T15:30:00+00:00",
  applied: true,
};

interface MockOptions {
  status: unknown;
  statusCode?: number;
  preview?: (route: Route) => Promise<void> | void;
  confirm?: (route: Route) => Promise<void> | void;
}

interface Calls {
  preview: string[];
  confirm: string[];
}

async function mockClassroom(page: Page, options: MockOptions): Promise<Calls> {
  const calls: Calls = { preview: [], confirm: [] };

  await page.route("**/api/v1/auth/login", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(session),
    });
  });
  await page.route("**/api/v1/auth/me", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(session),
    });
  });
  await page.route("**/api/v1/tenants/*/classroom/status", async (route) => {
    await route.fulfill({
      status: options.statusCode ?? 200,
      contentType: "application/json",
      body: JSON.stringify(options.status),
    });
  });
  await page.route("**/api/v1/tenants/*/classroom/publish", async (route) => {
    calls.preview.push(route.request().postData() ?? "");
    if (options.preview) {
      await options.preview(route);
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(previewBody),
    });
  });
  await page.route("**/api/v1/tenants/*/classroom/publish/*/confirm", async (route) => {
    calls.confirm.push(new URL(route.request().url()).pathname);
    if (options.confirm) {
      await options.confirm(route);
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(publishedBody),
    });
  });
  await page.route("**/api/v1/tenants/*/assignments", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([assignment]),
    });
  });

  return calls;
}

async function signInIfNeeded(page: Page) {
  const loginHeading = page.getByRole("heading", { name: "Entrar a la demo F1" });
  if (!(await loginHeading.count())) return;
  await page.getByLabel("Correo").fill("admin@demo.test");
  await page.getByLabel("Contraseña", { exact: true }).fill("synthetic-password");
  await page.getByLabel("Institución").selectOption(tenant);
  await page.getByRole("button", { name: "Entrar", exact: true }).click();
  await expect(loginHeading).toBeHidden();
}

async function openPanel(page: Page) {
  // The staff session lives in memory, so a full page load needs the form
  // again: sign in on the dashboard, then reopen the panel and sign in once
  // more if the reload dropped the session.
  await page.goto("/app");
  await signInIfNeeded(page);
  await page.goto("/app/f7");
  await signInIfNeeded(page);
}

test("a disabled adapter explains the authorization and offers the manual export", async ({
  page,
}) => {
  await mockClassroom(page, {
    status: {
      configured: false,
      provider: "disabled",
      reason:
        "Classroom no está configurado. El adaptador se entrega deshabilitado y no contacta servicios externos; usá la exportación manual.",
    },
  });

  await openPanel(page);

  await expect(page.getByRole("heading", { level: 1, name: "Classroom" })).toBeVisible();
  await expect(page.getByText(/está deshabilitada/i).first()).toBeVisible();
  await expect(page.getByText(/credenciales del proyecto/i).last()).toBeVisible();
  await expect(page.getByText(/autorización institucional/i).last()).toBeVisible();
  await expect(page.getByText(/no guarda tokens/i)).toBeVisible();
  await expect(page.getByRole("link", { name: /exportación manual/i }).first()).toHaveAttribute(
    "href",
    "/app/f6",
  );
  await expect(page.getByRole("button", { name: /preparar vista previa/i })).toHaveCount(0);
});

test("a configured adapter previews first and publishes only after confirming", async ({
  page,
}) => {
  const calls = await mockClassroom(page, {
    status: {
      configured: true,
      provider: "synthetic",
      reason: "Proveedor sintético local habilitado sólo para pruebas.",
    },
  });

  await openPanel(page);

  const prepare = page.getByRole("button", { name: /preparar vista previa/i });
  await expect(prepare).toBeVisible();
  await expect(prepare).toBeDisabled();
  await expect(page.getByRole("button", { name: /confirmar publicación/i })).toHaveCount(0);

  await page.getByLabel("ID del curso de Classroom").fill("course-math-7a");
  await page.getByLabel(/ID de la tarea/i).fill("task-own-1");
  await page.getByLabel(/confirmo que los ids/i).check();
  await expect(prepare).toBeEnabled();
  await prepare.click();

  const previewSection = page.getByRole("region", { name: /vista previa de publicación/i });
  await expect(previewSection.getByText("Matemática 7A")).toBeVisible();
  await expect(previewSection.getByText("Diagnóstico sintético")).toBeVisible();
  await expect(previewSection.getByText("course-math-7a")).toBeVisible();
  await expect(previewSection.getByText("task-own-1")).toBeVisible();
  await expect(previewSection.getByText("COD-7A")).toBeVisible();
  await expect(page.getByText(/todavía no se publicó nada/i)).toBeVisible();
  expect(calls.preview).toHaveLength(1);
  expect(JSON.parse(calls.preview[0])).toEqual({
    assignment_id: assignmentId,
    course_id: "course-math-7a",
    task_id: "task-own-1",
  });

  await page.getByRole("button", { name: /confirmar publicación/i }).click();

  await expect(
    page.getByText(/el enlace se publicó y el servidor confirmó la operación/i),
  ).toBeVisible();
  await expect(page.getByText(/synthetic:publish:course-math-7a/i)).toBeVisible();
  expect(calls.confirm).toEqual([`/api/v1/tenants/${tenant}/classroom/publish/${jobId}/confirm`]);
  // The consumed preview is not offered again.
  await expect(page.getByRole("button", { name: /confirmar publicación/i })).toHaveCount(0);

  const storage = await page.evaluate(() => ({
    local: Object.keys(localStorage),
    session: Object.keys(sessionStorage),
  }));
  expect(storage.local.filter((key) => /token|oauth|classroom/i.test(key))).toEqual([]);
  expect(storage.session.filter((key) => /token|oauth|classroom/i.test(key))).toEqual([]);
});

test("task_not_owned renders the T12 error with the manual export alternative", async ({
  page,
}) => {
  await mockClassroom(page, {
    status: {
      configured: true,
      provider: "synthetic",
      reason: "Proveedor sintético local habilitado sólo para pruebas.",
    },
    preview: async (route) => {
      await route.fulfill({
        status: 409,
        contentType: "application/json",
        body: JSON.stringify({
          code: "task_not_owned",
          message: "Task belongs to another OAuth project",
          alternative: "manual_export",
        }),
      });
    },
  });

  await openPanel(page);

  await page.getByLabel("ID del curso de Classroom").fill("course-math-7a");
  await page.getByLabel(/ID de la tarea/i).fill("task-foreign-1");
  await page.getByLabel(/confirmo que los ids/i).check();
  await page.getByRole("button", { name: /preparar vista previa/i }).click();

  await expect(page.getByText("task_not_owned")).toBeVisible();
  await expect(page.getByText(/pertenece a otro proyecto/i)).toBeVisible();
  await expect(page.getByText(/no se modificó nada/i)).toBeVisible();
  await expect(page.getByRole("link", { name: /exportación manual/i }).first()).toHaveAttribute(
    "href",
    "/app/f6",
  );
  await expect(page.getByRole("button", { name: /confirmar publicación/i })).toHaveCount(0);
});

test("permission_denied explains that the role cannot manage the adapter", async ({ page }) => {
  await mockClassroom(page, {
    status: { code: "permission_denied", message: "Permission denied" },
    statusCode: 403,
  });

  await openPanel(page);

  await expect(page.getByText("permission_denied")).toBeVisible();
  await expect(page.getByText(/tu rol no permite publicar/i)).toBeVisible();
  await expect(page.getByRole("link", { name: /exportación manual/i }).first()).toHaveAttribute(
    "href",
    "/app/f6",
  );
  await expect(page.getByRole("button", { name: /preparar vista previa/i })).toHaveCount(0);
});
