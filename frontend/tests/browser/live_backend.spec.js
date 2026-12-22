import { readFile } from "node:fs/promises";

import { expect, test } from "@playwright/test";

// The bundle server Playwright starts with `/v1` forwarded to the real
// temporary backend (`playwright.config.js` and `live_backend.py`).
const LIVE_APP = "http://127.0.0.1:4174";

const CANCEL_TEMPLATE = "browser-live-cancel";
const FAST_TEMPLATE = "browser-live-fast";
const FAIL_TEMPLATE = "browser-live-fail";

/**
 * A valid 40 x 40 label sheet with one small rectangle per label. Rendering its
 * 1,600 labels takes the real queue several seconds, which leaves a deterministic
 * window for the browser to open the job and cancel it before it finishes.
 */
function slowSheet() {
  const side = 40;
  return {
    renderspec: "1.0",
    id: CANCEL_TEMPLATE,
    name: "Browser cancel sheet",
    page: { width: side, height: side },
    stock: {
      width: 1.0,
      height: 1.0,
      rows: side,
      columns: side,
      margin_left: 0.0,
      margin_top: 0.0,
      horizontal_pitch: 1.0,
      vertical_pitch: 1.0,
    },
    layers: [
      {
        id: "base",
        name: "Base",
        objects: [
          {
            id: "box",
            type: "rect",
            x: 0.0,
            y: 0.0,
            width: 1.0,
            height: 1.0,
            fill_color: "#000",
          },
        ],
      },
    ],
    data: Array.from({ length: side * side }, () => ({})),
  };
}

async function fixtureDocument(path, id, name) {
  const document = JSON.parse(
    await readFile(new URL(path, import.meta.url), "utf8"),
  );
  document.id = id;
  document.name = name;
  return document;
}

async function seedTemplate(request, document) {
  const response = await request.post(`${LIVE_APP}/v1/templates`, { data: document });
  expect(response.status(), `POST /v1/templates for ${document.id}`).toBe(201);
}

async function submitJob(page, templateId, format) {
  await page.goto(`${LIVE_APP}/jobs`);
  await expect(page.getByRole("heading", { level: 1, name: "Jobs" })).toBeVisible();

  await page.locator("input[name='template_id']").fill(templateId);
  await page.locator("select[name='format']").selectOption(format);
  await page.getByRole("button", { name: "Submit", exact: true }).click();

  const accepted = page.locator(".jobs__accepted");
  await expect(accepted).toContainText("Submitted");
  const text = await accepted.textContent();
  const match = text?.match(/Submitted (\S+) with status/);
  expect(match, `submitted notice: ${text}`).not.toBeNull();
  return match[1];
}

/**
 * Read the per-job page again with Refresh until it shows `status`. This works
 * whether or not the built bundle also refreshes pending jobs on its own.
 */
async function waitForJobStatus(page, status) {
  await expect(async () => {
    await page.getByRole("button", { name: "Refresh", exact: true }).click();
    await expect(page.locator(".render-job__fields dd").nth(1)).toHaveText(status, {
      timeout: 1_000,
    });
  }).toPass({ timeout: 45_000 });
}

test("the jobs flow matches the real backend from submit through failure", async ({
  page,
  request,
}) => {
  test.setTimeout(90_000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));

  const fast = await fixtureDocument(
    "../../../specs/renderspec/examples/simple_label.json",
    FAST_TEMPLATE,
    "Browser fast label",
  );
  const failing = await fixtureDocument(
    "../../../tests/conformance/fixtures/renderspec/valid/minimal_valid.json",
    FAIL_TEMPLATE,
    "Browser failing label",
  );
  await seedTemplate(request, slowSheet());
  await seedTemplate(request, fast);
  await seedTemplate(request, failing);

  // Submit the slow job, open it from the jobs list and cancel it while pending.
  const cancelId = await submitJob(page, CANCEL_TEMPLATE, "pdf");
  await page.getByRole("link", { name: cancelId, exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Render job" })).toBeVisible();
  await expect(page.locator(".render-job__fields")).toBeVisible();

  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(page.locator("[role='status']")).toContainText(`Cancelled ${cancelId}`);
  await expect(page.locator(".render-job__fields dd").nth(1)).toHaveText("cancelled");
  await expect(page.getByRole("button", { name: "Cancel", exact: true })).toHaveCount(0);
  await expect(page.locator(".render-job__fields")).toContainText("None yet");

  // Submit a normal job, open it, wait for completion and download its output.
  const fastId = await submitJob(page, FAST_TEMPLATE, "pdf");
  await page.getByRole("link", { name: fastId, exact: true }).click();
  await expect(page.locator(".render-job__fields")).toBeVisible();
  await waitForJobStatus(page, "completed");

  const downloadEvent = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download", exact: true }).click();
  const download = await downloadEvent;
  expect(download.suggestedFilename()).toBe(`${fastId}.pdf`);
  const downloadPath = await download.path();
  expect(downloadPath).not.toBeNull();
  const pdf = await readFile(downloadPath);
  expect(pdf.subarray(0, 5).toString("ascii")).toBe("%PDF-");

  // Submit a PostScript job the renderer must refuse, open it and check the failure.
  const failId = await submitJob(page, FAIL_TEMPLATE, "postscript");
  await page.getByRole("link", { name: failId, exact: true }).click();
  await expect(page.locator(".render-job__fields")).toBeVisible();
  await waitForJobStatus(page, "failed");

  const fields = page.locator(".render-job__fields");
  await expect(fields).toContainText(
    "PostScript has no transparency; use PDF for a document with an opacity below 1.0 or a translucent colour",
  );
  await expect(fields).toContainText("None yet");
  await expect(page.getByRole("link", { name: "Download", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Cancel", exact: true })).toHaveCount(0);
  expect(errors).toEqual([]);
});
