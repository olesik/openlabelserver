import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import PrintJobsView from "../src/views/PrintJobsView.vue";

// The poll interval the details panel waits on, as `PrintJobsView.vue` sets it.
const POLL_MS = 1000;

function page(jobs, { index = 1, count = jobs.length, pages = 1 } = {}) {
  return {
    object: "list",
    data: jobs,
    pagination: {
      page: index,
      page_size: 20,
      total_items: count,
      total_pages: pages,
      has_next: index < pages,
      has_previous: index > 1,
    },
  };
}

function job(overrides = {}) {
  return {
    id: "prt_7f3a9b2c",
    object: "print_job",
    created_at: "2026-06-26T10:00:00Z",
    status: "queued",
    printer_id: "cups-printer-1",
    template_id: "shipping-label",
    stock_id: "stock_small",
    calibration_id: "cal_default",
    copies: 1,
    progress: 0,
    ...overrides,
  };
}

function answer({ status = 200, body = null, type = "application/json" } = {}) {
  const text = body === null ? "" : JSON.stringify(body);
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: "",
    headers: {
      get: (name) => (text && name.toLowerCase() === "content-type" ? type : null),
    },
    text: async () => text,
  };
}

function fetches(...responses) {
  const fetch = vi.fn();
  for (const response of responses) {
    fetch.mockResolvedValueOnce(response);
  }
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

async function mounted() {
  const wrapper = mount(PrintJobsView);
  await flushPromises();
  return wrapper;
}

function button(wrapper, name) {
  return wrapper.findAll("button").find((candidate) => candidate.text() === name);
}

async function advance(ms = POLL_MS) {
  await vi.advanceTimersByTimeAsync(ms);
  await flushPromises();
}

beforeEach(() => {
  // `setImmediate` stays real, so `flushPromises` still settles while the
  // details panel's poll interval is the only faked timer.
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("the print jobs screen", () => {
  it("lists every job with the columns §8.8 publishes and a dash for an omitted field", async () => {
    fetches(
      answer({
        body: page([
          job(),
          {
            id: "prt_minimal",
            object: "print_job",
            created_at: "2026-06-26T11:00:00Z",
            status: "failed",
            printer_id: "cups-printer-2",
            error: {
              type: "https://openlabelserver.org/errors/render-failed",
              message: "The template could not be rendered.",
            },
          },
        ]),
      }),
    );
    const wrapper = await mounted();

    const headers = wrapper.findAll("thead th").map((cell) => cell.text());
    expect(headers).toEqual([
      "Job",
      "Status",
      "Printer",
      "Template",
      "Stock",
      "Calibration",
      "Copies",
      "Progress",
      "Failure",
      "Created",
      "Actions",
    ]);

    const rows = wrapper.findAll("tbody tr");
    expect(rows).toHaveLength(2);
    expect(rows[0].text()).toContain("prt_7f3a9b2c");
    expect(rows[0].text()).toContain("queued");
    expect(rows[0].text()).toContain("cups-printer-1");
    expect(rows[0].text()).toContain("shipping-label");
    expect(rows[0].text()).toContain("stock_small");
    expect(rows[0].text()).toContain("cal_default");
    expect(rows[0].text()).toContain("1");
    expect(rows[0].text()).toContain("0%");
    expect(rows[0].text()).toContain("2026-06-26T10:00:00Z");
    expect(rows[0].text()).toContain("Details");
    expect(rows[0].text()).toContain("Cancel");

    expect(rows[1].text()).toContain("prt_minimal");
    expect(rows[1].text()).toContain("failed");
    expect(rows[1].text()).toContain("cups-printer-2");
    expect(rows[1].text()).toContain("The template could not be rendered.");
    expect(rows[1].findAll("td")[3].text()).toBe("—");
    expect(rows[1].findAll("td")[4].text()).toBe("—");
    expect(rows[1].findAll("td")[5].text()).toBe("—");
    expect(rows[1].findAll("td")[6].text()).toBe("—");
    expect(rows[1].findAll("td")[7].text()).toBe("—");
    expect(rows[1].text()).not.toContain("Cancel");
    expect(wrapper.text()).toContain("2 print jobs");
  });

  it("says so when the server holds no print job", async () => {
    fetches(answer({ body: page([]) }));
    const wrapper = await mounted();
    expect(wrapper.text()).toContain("No print jobs yet.");
    expect(wrapper.find("table").exists()).toBe(false);
  });

  it("reads one page at a time and says which page it shows", async () => {
    const fetch = fetches(
      answer({ body: page([job({ id: "prt_a" })], { count: 45, pages: 3 }) }),
      answer({
        body: page([job({ id: "prt_b" })], { index: 2, count: 45, pages: 3 }),
      }),
    );
    const wrapper = await mounted();
    const pager = () =>
      wrapper.findAll(".print-jobs__pager button").map((control) => ({
        text: control.text(),
        disabled: control.attributes("disabled") !== undefined,
      }));

    expect(fetch.mock.calls[0][0]).toBe("/v1/print-jobs?page=1");
    expect(wrapper.text()).toContain("45 print jobs");
    expect(wrapper.text()).toContain("Page 1 of 3");
    expect(pager()).toEqual([
      { text: "Previous", disabled: true },
      { text: "Next", disabled: false },
    ]);

    await wrapper.findAll(".print-jobs__pager button")[1].trigger("click");
    await flushPromises();

    expect(fetch.mock.calls[1][0]).toBe("/v1/print-jobs?page=2");
    expect(wrapper.find("tbody tr").text()).toContain("prt_b");
    expect(wrapper.text()).toContain("Page 2 of 3");
    expect(pager()).toEqual([
      { text: "Previous", disabled: false },
      { text: "Next", disabled: false },
    ]);
  });

  it("steps back when the page it asked for is empty while an earlier page holds jobs", async () => {
    const fetch = fetches(
      answer({ body: page([job({ id: "prt_a" })], { count: 21, pages: 2 }) }),
      answer({ body: page([], { index: 2, count: 20, pages: 2 }) }),
      answer({ body: page([job({ id: "prt_a" })], { count: 20, pages: 1 }) }),
    );
    const wrapper = await mounted();

    await wrapper.findAll(".print-jobs__pager button")[1].trigger("click");
    await flushPromises();

    expect(fetch.mock.calls.map(([target]) => target)).toEqual([
      "/v1/print-jobs?page=1",
      "/v1/print-jobs?page=2",
      "/v1/print-jobs?page=1",
    ]);
    expect(wrapper.find("tbody tr").text()).toContain("prt_a");
    expect(wrapper.find(".print-jobs__pager").exists()).toBe(false);
  });

  it("offers the six print job statuses and reads page one of the one chosen", async () => {
    const fetch = fetches(
      answer({ body: page([job()]) }),
      answer({ body: page([job({ id: "prt_done", status: "completed" })]) }),
      answer({ body: page([], { count: 0, pages: 0 }) }),
    );
    const wrapper = await mounted();
    const select = wrapper.find("select[name='status']");
    expect(select.findAll("option").map((option) => option.text())).toEqual([
      "All statuses",
      "queued",
      "rendering",
      "printing",
      "completed",
      "failed",
      "cancelled",
    ]);

    await select.setValue("completed");
    await flushPromises();
    expect(fetch.mock.calls[1][0]).toBe("/v1/print-jobs?page=1&status=completed");
    expect(wrapper.find("tbody tr").text()).toContain("prt_done");
    expect(wrapper.text()).toContain("1 print job with the status completed");

    await select.setValue("failed");
    await flushPromises();
    expect(fetch.mock.calls[2][0]).toBe("/v1/print-jobs?page=1&status=failed");
    expect(wrapper.text()).toContain("No print job holds the status failed.");
    expect(wrapper.find("table").exists()).toBe(false);
  });

  it("submits every field the form names, including the optional ids, then reads page one again", async () => {
    const accepted = job({
      id: "prt_new",
      status: "queued",
      copies: 3,
      stock_id: "stock_large",
      calibration_id: "cal_other",
    });
    const fetch = fetches(
      answer({ body: page([]) }),
      answer({ status: 202, body: accepted }),
      answer({ body: page([accepted]) }),
    );
    const wrapper = await mounted();

    await wrapper.find("input[name='template_id']").setValue("shipping-label");
    await wrapper.find("input[name='printer_id']").setValue("cups-printer-1");
    await wrapper.find("input[name='stock_id']").setValue("stock_large");
    await wrapper.find("input[name='calibration_id']").setValue("cal_other");
    await wrapper.find("input[name='copies']").setValue("3");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(fetch).toHaveBeenCalledTimes(3);
    const [target, init] = fetch.mock.calls[1];
    expect(target).toBe("/v1/print-jobs");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({
      template_id: "shipping-label",
      printer_id: "cups-printer-1",
      copies: 3,
      stock_id: "stock_large",
      calibration_id: "cal_other",
    });
    expect(fetch.mock.calls[2][0]).toBe("/v1/print-jobs?page=1");
    expect(wrapper.find("[role='status']").text()).toContain(
      "Submitted prt_new with status queued.",
    );
    expect(wrapper.find("tbody tr").text()).toContain("prt_new");
    expect(wrapper.find("tbody tr").text()).toContain("cal_other");
  });

  it("leaves the optional ids out and sends the default of one copy", async () => {
    const accepted = job({ id: "prt_min", stock_id: undefined, calibration_id: undefined });
    const fetch = fetches(
      answer({ body: page([]) }),
      answer({ status: 202, body: accepted }),
      answer({ body: page([accepted]) }),
    );
    const wrapper = await mounted();

    await wrapper.find("input[name='template_id']").setValue("shipping-label");
    await wrapper.find("input[name='printer_id']").setValue("cups-printer-1");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    const [target, init] = fetch.mock.calls[1];
    expect(target).toBe("/v1/print-jobs");
    expect(JSON.parse(init.body)).toEqual({
      template_id: "shipping-label",
      printer_id: "cups-printer-1",
      copies: 1,
    });
  });

  it("refuses copies that are not a whole number of at least one before sending", async () => {
    const fetch = fetches(answer({ body: page([]) }));
    const wrapper = await mounted();
    await wrapper.find("input[name='template_id']").setValue("shipping-label");
    await wrapper.find("input[name='printer_id']").setValue("cups-printer-1");

    for (const value of ["0", "1.5", "-2"]) {
      await wrapper.find("input[name='copies']").setValue(value);
      await wrapper.find("form").trigger("submit");
      await flushPromises();
      expect(fetch).toHaveBeenCalledTimes(1);
      expect(wrapper.find("[role='alert']").text()).toContain(
        "Copies must be a whole number of at least 1 (§8.8).",
      );
    }
    expect(wrapper.text()).not.toContain("Submitted");
  });

  it("refuses an id that is empty or outside the pattern OpenAPI publishes", async () => {
    const fetch = fetches(answer({ body: page([]) }));
    const wrapper = await mounted();
    const alert = () => wrapper.find("[role='alert']").text();

    await wrapper.find("form").trigger("submit");
    expect(alert()).toContain("Enter the id of the template to print.");

    await wrapper.find("input[name='template_id']").setValue("bad id");
    await wrapper.find("input[name='printer_id']").setValue("cups-printer-1");
    await wrapper.find("form").trigger("submit");
    expect(alert()).toContain(
      "The template id must use letters, numbers, underscores and hyphens (§8.8).",
    );

    await wrapper.find("input[name='template_id']").setValue("shipping-label");
    await wrapper.find("input[name='printer_id']").setValue("bad id");
    await wrapper.find("form").trigger("submit");
    expect(alert()).toContain(
      "The printer id must use letters, numbers, underscores, dots, colons and hyphens (§8.8).",
    );

    await wrapper.find("input[name='printer_id']").setValue("cups-printer-1");
    await wrapper.find("input[name='stock_id']").setValue("bad id");
    await wrapper.find("form").trigger("submit");
    expect(alert()).toContain(
      "The stock id must use letters, numbers, underscores and hyphens (§8.8).",
    );

    await wrapper.find("input[name='stock_id']").setValue("");
    await wrapper.find("input[name='calibration_id']").setValue("bad id");
    await wrapper.find("form").trigger("submit");
    expect(alert()).toContain(
      "The calibration id must use letters, numbers, underscores and hyphens (§8.8).",
    );
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("shows the server's problem, business code and tied profiles when the submission is rejected", async () => {
    const detail =
      "Multiple calibration profiles match printer cups-printer-1 at the same precedence level.";
    fetches(
      answer({ body: page([]) }),
      answer({
        status: 422,
        type: "application/problem+json",
        body: {
          type: "https://openlabelserver.org/errors/validation-error",
          title: "Validation Error",
          status: 422,
          detail,
          errors: [
            {
              field: "calibration_id",
              message: "Profiles cal_a and cal_b both match; specify calibration_id explicitly",
              code: "ambiguous-calibration-profile",
              context: { profiles: ["cal_a", "cal_b"], precedence: 1 },
            },
          ],
        },
      }),
    );
    const wrapper = await mounted();

    await wrapper.find("input[name='template_id']").setValue("shipping-label");
    await wrapper.find("input[name='printer_id']").setValue("cups-printer-1");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    const alert = wrapper.find("[role='alert']");
    expect(alert.exists()).toBe(true);
    expect(alert.text()).toContain(detail);
    expect(alert.text()).toContain("calibration_id");
    expect(alert.text()).toContain(
      "Profiles cal_a and cal_b both match; specify calibration_id explicitly",
    );
    expect(alert.text()).toContain("ambiguous-calibration-profile");
    expect(alert.text()).toContain("Tied profiles: cal_a, cal_b.");
    expect(wrapper.text()).not.toContain("Submitted");
  });

  it("reads one job for the Details panel and closes it again", async () => {
    const listed = job({ id: "prt_failed", status: "failed" });
    const detail = job({
      id: "prt_failed",
      status: "failed",
      progress: 60,
      copies: 2,
      updated_at: "2026-06-26T10:05:00Z",
      completed_at: "2026-06-26T10:05:00Z",
      error: {
        type: "https://openlabelserver.org/errors/render-failed",
        message: "Rasterization failed.",
        detail: "The printer ran out of memory.",
      },
    });
    const fetch = fetches(
      answer({ body: page([listed]) }),
      answer({ body: detail }),
    );
    const wrapper = await mounted();

    await button(wrapper, "Details").trigger("click");
    await flushPromises();

    expect(fetch.mock.calls[1][0]).toBe("/v1/print-jobs/prt_failed");
    const panel = wrapper.find(".print-jobs__detail");
    expect(panel.exists()).toBe(true);
    expect(panel.text()).toContain("Print job prt_failed");
    expect(panel.text()).toContain("failed");
    expect(panel.text()).toContain("60%");
    expect(panel.text()).toContain("cups-printer-1");
    expect(panel.text()).toContain("shipping-label");
    expect(panel.text()).toContain("stock_small");
    expect(panel.text()).toContain("cal_default");
    expect(panel.text()).toContain("2");
    expect(panel.text()).toContain("2026-06-26T10:00:00Z");
    expect(panel.text()).toContain("2026-06-26T10:05:00Z");
    expect(panel.text()).toContain("Rasterization failed.");

    await button(wrapper, "Close").trigger("click");
    expect(wrapper.find(".print-jobs__detail").exists()).toBe(false);
  });

  it("ignores an older Details answer and an answer that arrives after Close", async () => {
    const first = job({ id: "prt_first" });
    const second = job({ id: "prt_second" });
    const pending = [];
    const fetch = vi.fn();
    fetch.mockResolvedValueOnce(answer({ body: page([first, second]) }));
    fetch.mockImplementation(
      () =>
        new Promise((resolve) => {
          pending.push(resolve);
        }),
    );
    vi.stubGlobal("fetch", fetch);
    const wrapper = await mounted();

    const detailButtons = wrapper
      .findAll("tbody button")
      .filter((control) => control.text() === "Details");
    await detailButtons[0].trigger("click");
    await detailButtons[1].trigger("click");
    expect(pending).toHaveLength(2);

    pending[1](answer({ body: job({ id: "prt_second", status: "printing", progress: 25 }) }));
    await flushPromises();
    expect(wrapper.find(".print-jobs__detail").text()).toContain("printing");
    expect(wrapper.find(".print-jobs__detail").text()).toContain("25%");

    pending[0](answer({ body: job({ id: "prt_first", status: "completed", progress: 100 }) }));
    await flushPromises();
    expect(wrapper.find(".print-jobs__detail").text()).toContain("prt_second");
    expect(wrapper.find(".print-jobs__detail").text()).toContain("printing");
    expect(wrapper.find(".print-jobs__detail").text()).not.toContain("prt_first");

    await detailButtons[0].trigger("click");
    expect(pending).toHaveLength(3);
    await button(wrapper, "Close").trigger("click");
    pending[2](answer({ body: job({ id: "prt_first", status: "completed", progress: 100 }) }));
    await flushPromises();
    expect(wrapper.find(".print-jobs__detail").exists()).toBe(false);
  });

  it("shows the reason the server gave when the Details read is refused", async () => {
    const detail = "Print job prt_gone does not exist.";
    fetches(
      answer({ body: page([job({ id: "prt_gone" })]) }),
      answer({
        status: 404,
        type: "application/problem+json",
        body: {
          type: "https://openlabelserver.org/errors/not-found",
          title: "Not Found",
          status: 404,
          detail,
        },
      }),
    );
    const wrapper = await mounted();

    await button(wrapper, "Details").trigger("click");
    await flushPromises();

    expect(wrapper.find("[role='alert']").text()).toContain(detail);
    expect(wrapper.find(".print-jobs__detail dd").exists()).toBe(false);
  });

  it("offers Cancel only for queued, rendering and printing jobs, and cancels one through §8.8", async () => {
    const statuses = ["queued", "rendering", "printing", "completed", "failed", "cancelled"];
    const jobs = statuses.map((status, index) =>
      job({ id: `prt_${status}`, status, progress: index * 10 }),
    );
    const cancelled = { ...jobs[0], status: "cancelled", progress: 0 };
    const reloaded = [cancelled, ...jobs.slice(1)];
    const fetch = fetches(
      answer({ body: page(jobs) }),
      answer({ body: cancelled }),
      answer({ body: page(reloaded) }),
    );
    const wrapper = await mounted();
    const rows = wrapper.findAll("tbody tr");

    for (const [index, status] of statuses.entries()) {
      const labels = rows[index].findAll("button").map((control) => control.text());
      expect(labels.includes("Cancel"), `${status} cancel button`).toBe(
        ["queued", "rendering", "printing"].includes(status),
      );
      expect(labels[0]).toBe("Details");
    }

    const cancelButton = rows[0]
      .findAll("button")
      .find((control) => control.text() === "Cancel");
    await cancelButton.trigger("click");
    await flushPromises();

    expect(fetch).toHaveBeenCalledTimes(3);
    const [target, init] = fetch.mock.calls[1];
    expect(target).toBe("/v1/print-jobs/prt_queued");
    expect(init.method).toBe("DELETE");
    expect(fetch.mock.calls[2][0]).toBe("/v1/print-jobs?page=1");
    const status = wrapper.find("[role='status']").text();
    expect(status).toContain("Cancelled prt_queued. The server now reports cancelled.");
    expect(wrapper.findAll("tbody tr")[0].text()).toContain("cancelled");
    expect(wrapper.findAll("tbody tr")[0].findAll("button").map((control) => control.text())).toEqual([
      "Details",
    ]);
  });

  it("shows the reason the server gave when it refuses a cancel", async () => {
    const detail = 'Print job "prt_q" has already finished.';
    fetches(
      answer({ body: page([job({ id: "prt_q" })]) }),
      answer({
        status: 409,
        type: "application/problem+json",
        body: {
          type: "https://openlabelserver.org/errors/conflict",
          title: "Conflict",
          status: 409,
          detail,
        },
      }),
    );
    const wrapper = await mounted();

    const cancelButton = wrapper
      .findAll("tbody button")
      .find((control) => control.text() === "Cancel");
    await cancelButton.trigger("click");
    await flushPromises();

    expect(wrapper.find("[role='alert']").text()).toContain(detail);
    expect(wrapper.text()).not.toContain("Cancelled prt_q");
    expect(wrapper.find("tbody tr").text()).toContain("queued");
  });

  it("steps back a page when a cancel empties the page it was reading", async () => {
    const first = job({ id: "prt_a" });
    const second = job({ id: "prt_b" });
    const fetch = fetches(
      answer({ body: page([first], { count: 21, pages: 2 }) }),
      answer({ body: page([second], { index: 2, count: 21, pages: 2 }) }),
      answer({ body: { ...second, status: "cancelled" } }),
      answer({ body: page([], { index: 2, count: 20, pages: 2 }) }),
      answer({ body: page([first], { count: 20, pages: 1 }) }),
    );
    const wrapper = await mounted();

    await wrapper.findAll(".print-jobs__pager button")[1].trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("Page 2 of 2");

    const cancelButton = wrapper
      .findAll("tbody button")
      .find((control) => control.text() === "Cancel");
    await cancelButton.trigger("click");
    await flushPromises();

    expect(fetch.mock.calls.map(([target]) => target)).toEqual([
      "/v1/print-jobs?page=1",
      "/v1/print-jobs?page=2",
      "/v1/print-jobs/prt_b",
      "/v1/print-jobs?page=2",
      "/v1/print-jobs?page=1",
    ]);
    expect(wrapper.find("tbody tr").text()).toContain("prt_a");
    expect(wrapper.find(".print-jobs__pager").exists()).toBe(false);
  });

  it("shows the reason the list could not be read, and reads it again on Refresh", async () => {
    const fetch = fetches(
      answer({
        status: 503,
        type: "application/problem+json",
        body: {
          type: "https://openlabelserver.org/errors/service-unavailable",
          title: "Service Unavailable",
          status: 503,
          detail: "The print queue is not running.",
        },
      }),
      answer({ body: page([job()]) }),
    );
    const wrapper = await mounted();

    expect(wrapper.find("[role='alert']").text()).toContain("The print queue is not running.");

    await button(wrapper, "Refresh").trigger("click");
    await flushPromises();

    expect(fetch).toHaveBeenCalledTimes(2);
    expect(wrapper.find("[role='alert']").exists()).toBe(false);
    expect(wrapper.find("tbody tr").text()).toContain("queued");
  });

  it("reads a pending job's details again until it finishes and then stops", async () => {
    const listed = job({ id: "prt_pending" });
    const fetch = fetches(
      answer({ body: page([listed]) }),
      answer({ body: job({ id: "prt_pending", status: "queued", progress: 0 }) }),
      answer({ body: job({ id: "prt_pending", status: "rendering", progress: 30 }) }),
      answer({ body: job({ id: "prt_pending", status: "printing", progress: 70 }) }),
      answer({ body: job({ id: "prt_pending", status: "completed", progress: 100 }) }),
    );
    const wrapper = await mounted();

    await button(wrapper, "Details").trigger("click");
    await flushPromises();
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(wrapper.find(".print-jobs__detail").text()).toContain("queued");

    await advance();
    expect(fetch.mock.calls[2][0]).toBe("/v1/print-jobs/prt_pending");
    expect(wrapper.find(".print-jobs__detail").text()).toContain("rendering");
    expect(wrapper.find(".print-jobs__detail").text()).toContain("30%");

    await advance();
    expect(fetch.mock.calls[3][0]).toBe("/v1/print-jobs/prt_pending");
    expect(wrapper.find(".print-jobs__detail").text()).toContain("printing");

    await advance();
    expect(fetch.mock.calls[4][0]).toBe("/v1/print-jobs/prt_pending");
    expect(wrapper.find(".print-jobs__detail").text()).toContain("completed");
    expect(wrapper.find(".print-jobs__detail").text()).toContain("100%");

    await advance();
    expect(fetch).toHaveBeenCalledTimes(5);
  });

  it("keeps the open details on screen while an automatic read is on its way", async () => {
    let finish;
    const fetch = vi.fn();
    fetch.mockResolvedValueOnce(answer({ body: page([job({ id: "prt_pending" })]) }));
    fetch.mockResolvedValueOnce(
      answer({ body: job({ id: "prt_pending", status: "queued", progress: 0 }) }),
    );
    fetch.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    );
    vi.stubGlobal("fetch", fetch);
    const wrapper = await mounted();

    await button(wrapper, "Details").trigger("click");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(POLL_MS);
    expect(fetch).toHaveBeenCalledTimes(3);
    expect(wrapper.find(".print-jobs__detail").text()).toContain("queued");
    expect(wrapper.text()).not.toContain("Reading the print job…");

    finish(answer({ body: job({ id: "prt_pending", status: "completed", progress: 100 }) }));
    await flushPromises();
    expect(wrapper.find(".print-jobs__detail").text()).toContain("completed");
  });

  it("stops reading pending details after Close and when the screen is left", async () => {
    const fetch = fetches(
      answer({ body: page([job({ id: "prt_pending" })]) }),
      answer({ body: job({ id: "prt_pending", status: "queued" }) }),
      answer({ body: job({ id: "prt_pending", status: "rendering" }) }),
    );
    const wrapper = await mounted();

    await button(wrapper, "Details").trigger("click");
    await flushPromises();
    await button(wrapper, "Close").trigger("click");
    await advance();
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(wrapper.find(".print-jobs__detail").exists()).toBe(false);

    const secondFetch = fetches(
      answer({ body: page([job({ id: "prt_pending" })]) }),
      answer({ body: job({ id: "prt_pending", status: "queued" }) }),
    );
    const second = await mounted();
    await button(second, "Details").trigger("click");
    await flushPromises();
    second.unmount();
    await advance();
    expect(secondFetch).toHaveBeenCalledTimes(2);
  });

  it("stops automatic details reads when a pending read fails and shows the reason", async () => {
    const detail = "The print queue is not running.";
    const fetch = fetches(
      answer({ body: page([job({ id: "prt_pending" })]) }),
      answer({ body: job({ id: "prt_pending", status: "queued" }) }),
      answer({
        status: 503,
        type: "application/problem+json",
        body: {
          type: "https://openlabelserver.org/errors/service-unavailable",
          title: "Service Unavailable",
          status: 503,
          detail,
        },
      }),
    );
    const wrapper = await mounted();

    await button(wrapper, "Details").trigger("click");
    await flushPromises();
    await advance();
    expect(fetch).toHaveBeenCalledTimes(3);
    expect(wrapper.find("[role='alert']").text()).toContain(detail);
    expect(wrapper.find(".print-jobs__detail dd").exists()).toBe(false);

    await advance();
    expect(fetch).toHaveBeenCalledTimes(3);
  });
});
