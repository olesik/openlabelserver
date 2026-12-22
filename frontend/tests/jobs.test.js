import { flushPromises, mount } from "@vue/test-utils";
import { createMemoryHistory, createRouter } from "vue-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { routes } from "../src/router/index.js";
import JobsView from "../src/views/JobsView.vue";

// The poll interval the jobs screen waits on, as `JobsView.vue` sets it.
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
    id: "rnd_7f3a9b2c",
    object: "render_job",
    created_at: "2026-06-26T10:00:00Z",
    status: "queued",
    output: { format: "pdf", dpi: 300 },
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
  const router = createRouter({ history: createMemoryHistory(), routes });
  await router.push("/jobs");
  await router.isReady();
  const wrapper = mount(JobsView, { global: { plugins: [router] } });
  await flushPromises();
  return wrapper;
}

async function advance(ms = POLL_MS) {
  await vi.advanceTimersByTimeAsync(ms);
  await flushPromises();
}

beforeEach(() => {
  // `setImmediate` stays real, so `flushPromises` still settles while the
  // screen's poll interval is the only faked timer.
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("the jobs screen", () => {
  it("lists every job with the status the server gave and the output it published", async () => {
    fetches(
      answer({
        body: page([
          job(),
          job({
            id: "rnd_7f3a9b2d",
            status: "completed",
            output: { format: "postscript", dpi: 600 },
            output_url: "/v1/render-jobs/rnd_7f3a9b2d/output",
          }),
        ]),
      }),
    );
    const wrapper = await mounted();

    const rows = wrapper.findAll("tbody tr");
    expect(rows).toHaveLength(2);
    expect(rows[0].text()).toContain("rnd_7f3a9b2c");
    expect(rows[0].text()).toContain("queued");
    expect(rows[0].text()).toContain("None yet");
    const jobLink = rows[0].find("a");
    expect(jobLink.text()).toBe("rnd_7f3a9b2c");
    expect(jobLink.attributes("href")).toBe("/jobs/rnd_7f3a9b2c");
    expect(rows[0].findAll("a")).toHaveLength(1);

    expect(rows[1].text()).toContain("completed");
    expect(rows[1].text()).toContain("postscript");
    const links = rows[1].findAll("a");
    expect(links[0].attributes("href")).toBe("/jobs/rnd_7f3a9b2d");
    const link = links.find((candidate) => candidate.text() === "Download");
    expect(link.attributes("href")).toBe("/v1/render-jobs/rnd_7f3a9b2d/output");
    expect(link.attributes("download")).toBe("rnd_7f3a9b2d.ps");
    expect(wrapper.text()).toContain("2 render jobs");
  });

  it("downloads a completed job through the operation §8.7 publishes when no output_url is given", async () => {
    fetches(answer({ body: page([job({ id: "rnd_9", status: "completed" })]) }));
    const wrapper = await mounted();
    const link = wrapper.findAll("tbody a").find((candidate) => candidate.text() === "Download");
    expect(link.attributes("href")).toBe("/v1/render-jobs/rnd_9/output");
    expect(link.attributes("download")).toBe("rnd_9.pdf");
  });

  it("says so when the server holds no job", async () => {
    fetches(answer({ body: page([]) }));
    const wrapper = await mounted();
    expect(wrapper.text()).toContain("No render jobs yet.");
    expect(wrapper.find("table").exists()).toBe(false);
  });

  it("submits the template and format the form names, then reads the list again", async () => {
    const accepted = job();
    const fetch = fetches(
      answer({ body: page([]) }),
      answer({ status: 202, body: accepted }),
      answer({
        body: page([{ ...accepted, status: "completed", output_url: `/v1/render-jobs/${accepted.id}/output` }]),
      }),
    );
    const wrapper = await mounted();

    await wrapper.find("input[name='template_id']").setValue("shipping-label");
    await wrapper.find("select[name='format']").setValue("postscript");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(fetch).toHaveBeenCalledTimes(3);
    const [target, init] = fetch.mock.calls[1];
    expect(target).toBe("/v1/render-jobs");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({
      template_id: "shipping-label",
      output: { format: "postscript" },
    });
    expect(fetch.mock.calls[2][0]).toBe("/v1/render-jobs?page=1");
    expect(wrapper.text()).toContain(`Submitted ${accepted.id} with status queued.`);
    expect(wrapper.find("tbody tr").text()).toContain("completed");
    const download = wrapper
      .findAll("tbody a")
      .find((candidate) => candidate.text() === "Download");
    expect(download.attributes("href")).toBe(`/v1/render-jobs/${accepted.id}/output`);
  });

  it("shows the reasons the server gave when the submission is rejected", async () => {
    const detail = "Template shipping-label does not exist.";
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
          errors: [{ field: "template_id", message: "must name a stored template" }],
        },
      }),
    );
    const wrapper = await mounted();

    await wrapper.find("input[name='template_id']").setValue("shipping-label");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    const alert = wrapper.find("[role='alert']");
    expect(alert.exists()).toBe(true);
    expect(alert.text()).toContain(detail);
    expect(alert.text()).toContain("template_id");
    expect(alert.text()).toContain("must name a stored template");
    expect(wrapper.text()).not.toContain("Submitted");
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
          detail: "The render queue is not running.",
        },
      }),
      answer({ body: page([job()]) }),
    );
    const wrapper = await mounted();

    expect(wrapper.find("[role='alert']").text()).toContain("The render queue is not running.");

    const refresh = wrapper.findAll("button").find((button) => button.text() === "Refresh");
    await refresh.trigger("click");
    await flushPromises();

    expect(fetch).toHaveBeenCalledTimes(2);
    expect(wrapper.find("[role='alert']").exists()).toBe(false);
    expect(wrapper.find("tbody tr").text()).toContain("queued");
  });

  it("reads one page at a time and says which page it shows", async () => {
    const fetch = fetches(
      answer({ body: page([job({ id: "rnd_a" })], { count: 45, pages: 3 }) }),
      answer({ body: page([job({ id: "rnd_b" })], { index: 2, count: 45, pages: 3 }) }),
    );
    const wrapper = await mounted();
    const pager = () =>
      wrapper.findAll(".jobs__pager button").map((button) => ({
        text: button.text(),
        disabled: button.attributes("disabled") !== undefined,
      }));

    expect(fetch.mock.calls[0][0]).toBe("/v1/render-jobs?page=1");
    expect(wrapper.text()).toContain("45 render jobs");
    expect(wrapper.text()).toContain("Page 1 of 3");
    expect(pager()).toEqual([
      { text: "Previous", disabled: true },
      { text: "Next", disabled: false },
    ]);

    await wrapper.findAll(".jobs__pager button")[1].trigger("click");
    await flushPromises();

    expect(fetch.mock.calls[1][0]).toBe("/v1/render-jobs?page=2");
    expect(wrapper.find("tbody tr").text()).toContain("rnd_b");
    expect(wrapper.text()).toContain("Page 2 of 3");
    // The third page is the last one, so Next stays offered here.
    expect(pager()).toEqual([
      { text: "Previous", disabled: false },
      { text: "Next", disabled: false },
    ]);
  });

  it("reads page one of the status the filter names", async () => {
    const fetch = fetches(
      answer({ body: page([job()]) }),
      answer({ body: page([job({ id: "rnd_done", status: "completed" })]) }),
    );
    const wrapper = await mounted();

    await wrapper.find("select[name='status']").setValue("completed");
    await flushPromises();

    expect(fetch.mock.calls[1][0]).toBe("/v1/render-jobs?page=1&status=completed");
    expect(wrapper.find("tbody tr").text()).toContain("rnd_done");
    expect(wrapper.text()).toContain("1 render job with the status completed");
  });

  it("clears the submission notice when the filter changes or a job is cancelled", async () => {
    const accepted = job({ id: "rnd_submitted" });
    const cancelled = { ...accepted, status: "cancelled" };
    const fetch = fetches(
      answer({ body: page([]) }),
      answer({ status: 202, body: accepted }),
      answer({ body: page([accepted]) }),
      answer({ body: page([]) }),
      answer({ body: page([accepted]) }),
      answer({ body: cancelled }),
      answer({ body: page([cancelled]) }),
    );
    const wrapper = await mounted();

    await wrapper.find("input[name='template_id']").setValue("shipping-label");
    await wrapper.find("form").trigger("submit");
    await flushPromises();
    expect(wrapper.text()).toContain(`Submitted ${accepted.id} with status queued.`);

    await wrapper.find("select[name='status']").setValue("completed");
    await flushPromises();
    expect(wrapper.text()).not.toContain("Submitted");

    await wrapper.find("select[name='status']").setValue("");
    await flushPromises();
    await wrapper.find("tbody button").trigger("click");
    await flushPromises();

    expect(fetch.mock.calls[4][0]).toBe("/v1/render-jobs?page=1");
    expect(wrapper.text()).toContain(
      `Cancelled ${accepted.id}. The server now reports cancelled.`,
    );
    expect(wrapper.text()).not.toContain("Submitted");
  });

  it("says when no job holds the status the filter names", async () => {
    fetches(answer({ body: page([job()]) }), answer({ body: page([], { count: 0, pages: 0 }) }));
    const wrapper = await mounted();

    await wrapper.find("select[name='status']").setValue("failed");
    await flushPromises();

    expect(wrapper.text()).toContain("No render job holds the status failed.");
    expect(wrapper.find("table").exists()).toBe(false);
  });

  it("cancels a pending job through the operation §8.7 publishes", async () => {
    const queued = job({ id: "rnd_q" });
    const fetch = fetches(
      answer({ body: page([queued]) }),
      answer({ body: { ...queued, status: "cancelled" } }),
      answer({ body: page([{ ...queued, status: "cancelled" }]) }),
    );
    const wrapper = await mounted();

    await wrapper.find("tbody button").trigger("click");
    await flushPromises();

    expect(fetch).toHaveBeenCalledTimes(3);
    const [target, init] = fetch.mock.calls[1];
    expect(target).toBe("/v1/render-jobs/rnd_q");
    expect(init.method).toBe("DELETE");
    expect(fetch.mock.calls[2][0]).toBe("/v1/render-jobs?page=1");
    const status = wrapper.find("[role='status']").text();
    expect(status).toContain("Cancelled rnd_q");
    expect(status).toContain("cancelled");
    expect(wrapper.find("tbody tr").text()).toContain("cancelled");
  });

  it("offers Cancel only for a job the lifecycle still lets reach cancelled", async () => {
    fetches(
      answer({
        body: page([job({ id: "rnd_q" }), job({ id: "rnd_c", status: "completed" })]),
      }),
    );
    const wrapper = await mounted();
    const rows = wrapper.findAll("tbody tr");

    expect(rows[0].find("button").text()).toBe("Cancel");
    expect(rows[1].find("button").exists()).toBe(false);
    expect(rows[1].text()).toContain("—");
  });

  it("shows the reason the server gave when it refuses a cancel", async () => {
    const detail = 'The render job "rnd_q" has already finished.';
    fetches(
      answer({ body: page([job({ id: "rnd_q" })]) }),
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

    await wrapper.find("tbody button").trigger("click");
    await flushPromises();

    expect(wrapper.find("[role='alert']").text()).toContain(detail);
    expect(wrapper.text()).not.toContain("Cancelled rnd_q");
  });

  it("steps back a page when the page it was reading is now empty", async () => {
    const first = job({ id: "rnd_a" });
    const second = job({ id: "rnd_b" });
    const fetch = fetches(
      answer({ body: page([first], { count: 21, pages: 2 }) }),
      answer({ body: page([second], { index: 2, count: 21, pages: 2 }) }),
      answer({ body: { ...second, status: "cancelled" } }),
      answer({ body: page([], { index: 2, count: 20, pages: 2 }) }),
      answer({ body: page([first], { count: 20, pages: 1 }) }),
    );
    const wrapper = await mounted();

    await wrapper.findAll(".jobs__pager button")[1].trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("Page 2 of 2");

    await wrapper.find("tbody button").trigger("click");
    await flushPromises();

    expect(fetch.mock.calls[2][0]).toBe("/v1/render-jobs/rnd_b");
    expect(fetch.mock.calls[3][0]).toBe("/v1/render-jobs?page=2");
    expect(fetch.mock.calls[4][0]).toBe("/v1/render-jobs?page=1");
    expect(wrapper.find("tbody tr").text()).toContain("rnd_a");
    expect(wrapper.find(".jobs__pager").exists()).toBe(false);
  });

  it("reads a pending page again until every job finishes and then stops", async () => {
    const fetch = fetches(
      answer({ body: page([job()]) }),
      answer({ body: page([job({ status: "processing", progress: 50 })]) }),
      answer({ body: page([job({ status: "completed", progress: 100 })]) }),
    );
    const wrapper = await mounted();

    expect(fetch).toHaveBeenCalledTimes(1);
    expect(wrapper.find("tbody tr").text()).toContain("queued");

    await advance();
    expect(fetch.mock.calls[1][0]).toBe("/v1/render-jobs?page=1");
    expect(wrapper.find("tbody tr").text()).toContain("processing");
    expect(wrapper.find("tbody button").text()).toBe("Cancel");

    await advance();
    expect(fetch.mock.calls[2][0]).toBe("/v1/render-jobs?page=1");
    expect(wrapper.find("tbody tr").text()).toContain("completed");
    expect(wrapper.find("tbody button").exists()).toBe(false);

    await advance();
    expect(fetch).toHaveBeenCalledTimes(3);
    expect(wrapper.text()).not.toContain("Reading render jobs…");
  });

  it("keeps the table on screen while an automatic read is on its way", async () => {
    let finish;
    const fetch = vi.fn();
    fetch.mockResolvedValueOnce(answer({ body: page([job()]) }));
    fetch.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    );
    vi.stubGlobal("fetch", fetch);
    const wrapper = await mounted();

    await vi.advanceTimersByTimeAsync(POLL_MS);
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(wrapper.find("tbody tr").text()).toContain("queued");
    expect(wrapper.text()).not.toContain("Reading render jobs…");

    finish(answer({ body: page([job({ status: "completed", progress: 100 })]) }));
    await flushPromises();
    expect(wrapper.find("tbody tr").text()).toContain("completed");
  });

  it("stops automatic reads when the server refuses a pending read", async () => {
    const detail = "The render queue is not running.";
    const fetch = fetches(
      answer({ body: page([job()]) }),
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

    await advance();
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(wrapper.find("[role='alert']").text()).toContain(detail);
    expect(wrapper.find("tbody tr").text()).toContain("queued");

    await advance();
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it("stops reading a pending page when the screen is left", async () => {
    const fetch = fetches(
      answer({ body: page([job()]) }),
      answer({ body: page([job({ status: "processing" })]) }),
    );
    const wrapper = await mounted();

    wrapper.unmount();
    await advance();

    expect(fetch).toHaveBeenCalledTimes(1);
  });
});
