import { expect, test } from "@playwright/test";

/**
 * The browser smoke test: load the built bundle and open every screen.
 *
 * The unit tests mount each screen in jsdom against a mocked `fetch`, so they
 * cannot see a bundle that does not build into a working application: a router
 * path the server answers with a 404, a module that throws as it loads, a
 * component that fails to mount in a real browser. This test loads `dist/`
 * through the server the `app` image runs, with `/v1` forwarded to a stub API
 * (`stub_backend.py`), and requires every screen to render its heading and the
 * application shell with no uncaught error in the page.
 *
 * The paths are the ones `tests/routes.test.js` holds the router to, so a new
 * screen fails there until it joins this list.
 */
const screens = [
  { path: "/editor", heading: "Label editor" },
  { path: "/preview", heading: "Preview" },
  { path: "/library", heading: "Library" },
  { path: "/assets", heading: "Assets" },
  { path: "/stocks", heading: "Stocks" },
  { path: "/printers", heading: "Printers" },
  { path: "/calibrations", heading: "Calibration wizard" },
  { path: "/jobs", heading: "Jobs" },
  { path: "/print-jobs", heading: "Print jobs" },
];

async function open(page, path) {
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const response = await page.goto(path);
  expect(response?.ok(), `${path} was answered ${response?.status()}`).toBe(true);
  return errors;
}

for (const screen of screens) {
  test(`${screen.path} renders in the browser`, async ({ page }) => {
    const errors = await open(page, screen.path);

    await expect(page.getByRole("heading", { level: 1 })).toHaveText(screen.heading);
    await expect(page.locator(".shell")).toBeVisible();
    await expect(page.getByRole("navigation", { name: "Sections" })).toBeVisible();

    expect(errors, `the page threw while ${screen.path} mounted`).toEqual([]);
  });
}

test("the root path is the editor", async ({ page }) => {
  await open(page, "/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Label editor");
});

test("the jobs screen reads the API through the server that serves the bundle", async ({
  page,
}) => {
  // The stub holds no jobs, so this text is the answer the screen built from the
  // §6.2 envelope it received. A bundle that could not reach `/v1` shows a
  // problem instead, and a page that never mounted cannot show either.
  const errors = await open(page, "/jobs");

  await expect(page.getByText("No render jobs yet.")).toBeVisible();
  expect(errors).toEqual([]);
});

test("the stocks screen reads the API through the server that serves the bundle", async ({
  page,
}) => {
  // The stub stores no stock, and a screen that could not reach `/v1/stocks` shows
  // its problem instead of the empty catalog.
  const errors = await open(page, "/stocks");

  await expect(
    page.getByText("No stocks yet. The server stores no StockSpec document."),
  ).toBeVisible();
  expect(errors).toEqual([]);
});

test("the library screen reads the API through the server that serves the bundle", async ({
  page,
}) => {
  // Same reason as the jobs case: the stub stores no template, and a screen that
  // could not reach `/v1/templates` shows its problem instead of the empty catalog.
  const errors = await open(page, "/library");

  await expect(
    page.getByText("No templates yet. The editor stores a new one from the document it holds."),
  ).toBeVisible();
  expect(errors).toEqual([]);
});

test("the assets screen reads the API through the server that serves the bundle", async ({
  page,
}) => {
  // Same reason as the jobs case: the stub stores no asset, and a screen that
  // could not reach `/v1/assets` shows its problem instead of the empty catalog.
  const errors = await open(page, "/assets");

  await expect(page.getByText("No assets yet. Upload a file to store one.")).toBeVisible();
  expect(errors).toEqual([]);
});

test("the printers screen reads the API through the server that serves the bundle", async ({
  page,
}) => {
  // Same reason as the jobs case: the stub discovered no printer, and a screen
  // that could not reach `/v1/printers` shows its problem instead of the empty list.
  const errors = await open(page, "/printers");

  await expect(
    page.getByText("No printers yet. Discover printers to find the queues the CUPS server reports."),
  ).toBeVisible();
  expect(errors).toEqual([]);
});

test("the calibration wizard reads the API through the server that serves the bundle", async ({
  page,
}) => {
  // The stub stores no calibration profile, and a screen that could not reach
  // `/v1/calibrations` shows its problem instead of the empty catalog.
  const errors = await open(page, "/calibrations");

  await expect(
    page.getByText("No calibration profiles yet. Start the calibration wizard to store one."),
  ).toBeVisible();
  expect(errors).toEqual([]);
});

test("the print jobs screen reads the API through the server that serves the bundle", async ({
  page,
}) => {
  // The stub stores no print job, and a screen that could not reach
  // `/v1/print-jobs` shows its problem instead of the empty list.
  const errors = await open(page, "/print-jobs");

  await expect(page.getByText("No print jobs yet.")).toBeVisible();
  expect(errors).toEqual([]);
});

test("the per-job render job page renders in the browser", async ({ page }) => {
  // The stub holds no single job, so its 404 problem is what the page reads;
  // the heading and the link back to the jobs list prove the route mounted.
  const errors = await open(page, "/jobs/rnd_missing");

  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Render job");
  await expect(page.getByRole("link", { name: "Back to jobs" })).toBeVisible();
  await expect(page.getByRole("alert")).toContainText("The smoke-test stub serves no operation");
  expect(errors).toEqual([]);
});
