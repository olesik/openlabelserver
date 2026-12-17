import { flushPromises, mount } from "@vue/test-utils";
import { createMemoryHistory, createRouter } from "vue-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../src/App.vue";
import { routes } from "../src/router/index.js";

// The poll interval the per-job page waits on, as `RenderJobView.vue` sets it.
const POLL_MS = 1000;

function job(overrides = {}) {
  return {
    id: "rnd_7f3a9b2c",
    object: "render_job",
    created_at: "2026-06-26T10:00:00Z",
    status: "queued",
    template_id: "shipping-label",
    stock_id: "shipping-4x6",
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

async function mounted(id = "rnd_7f3a9b2c") {
  const router = createRouter({ history: createMemoryHistory(), routes });
  await router.push(`/jobs/${id}`);
  await router.isReady();
  const wrapper = mount(App, { global: { plugins: [router] } });
  await flushPromises();
  return wrapper;
}

function fields(wrapper) {
  const labels = wrapper.findAll(".render-job__fields dt").map((node) => node.text());
  const values = wrapper.findAll(".render-job__fields dd").map((node) => node.text());
  return Object.fromEntries(labels.map((label, index) => [label, values[index]]));
}

function cancelButton(wrapper) {
  return wrapper.findAll("button").find((button) => button.text() === "Cancel");
}

async function advance(ms = POLL_MS) {
  await vi.advanceTimersByTimeAsync(ms);
  await flushPromises();
}

beforeEach(() => {
  // `setImmediate` stays real, so `flushPromises` still settles while the
  // page's poll interval is the only faked timer.
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("the per-job render job page", () => {
  it("reads the job and shows every published field and its output link", async () => {
    const fetch = fetches(
      answer({
        body: job({
          status: "completed",
          progress: 100,
          updated_at: "2026-06-26T10:00:05Z",
          completed_at: "2026-06-26T10:00:05Z",
          output_url: "/v1/render-jobs/rnd_7f3a9b2c/output",
          output_sha256: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        }),
      }),
    );
    const wrapper = await mounted();

    expect(fetch.mock.calls[0][0]).toBe("/v1/render-jobs/rnd_7f3a9b2c");
    expect(wrapper.find("main h1").text()).toBe("Render job");
    expect(wrapper.find(".render-job__back a").text()).toBe("Back to jobs");
    expect(wrapper.find(".render-job__back a").attributes("href")).toBe("/jobs");
    expect(fields(wrapper)).toEqual({
      "Job id": "rnd_7f3a9b2c",
      Status: "completed",
      Progress: "100%",
      Template: "shipping-label",
      Stock: "shipping-4x6",
      "Output format": "pdf",
      DPI: "300",
      Created: "2026-06-26T10:00:00Z",
      Updated: "2026-06-26T10:00:05Z",
      Completed: "2026-06-26T10:00:05Z",
      Failure: "—",
      "Output SHA-256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      Output: "Download",
    });
    const link = wrapper.find(".render-job__fields a");
    expect(link.attributes("href")).toBe("/v1/render-jobs/rnd_7f3a9b2c/output");
    expect(link.attributes("download")).toBe("rnd_7f3a9b2c.pdf");
    expect(cancelButton(wrapper)).toBeUndefined();
  });

  it("downloads a completed postscript job through §8.7 when no output_url is given", async () => {
    fetches(
      answer({
        body: job({
          id: "rnd_ps",
          status: "completed",
          output: { format: "postscript", dpi: 600 },
        }),
      }),
    );
    const wrapper = await mounted("rnd_ps");

    expect(fields(wrapper)["Output format"]).toBe("postscript");
    expect(fields(wrapper).DPI).toBe("600");
    const link = wrapper.find(".render-job__fields a");
    expect(link.attributes("href")).toBe("/v1/render-jobs/rnd_ps/output");
    expect(link.attributes("download")).toBe("rnd_ps.ps");
  });

  it("shows a dash for a field the resource omits and offers Cancel for a pending job", async () => {
    fetches(
      answer({
        body: {
          id: "rnd_min",
          object: "render_job",
          created_at: "2026-06-26T10:00:00Z",
          status: "queued",
          progress: 0,
        },
      }),
    );
    const wrapper = await mounted("rnd_min");

    expect(fields(wrapper)).toEqual({
      "Job id": "rnd_min",
      Status: "queued",
      Progress: "0%",
      Template: "—",
      Stock: "—",
      "Output format": "—",
      DPI: "—",
      Created: "2026-06-26T10:00:00Z",
      Updated: "—",
      Completed: "—",
      Failure: "—",
      "Output SHA-256": "—",
      Output: "None yet",
    });
    expect(cancelButton(wrapper)).toBeDefined();
  });

  it("cancels a pending job and shows the job the server answers with", async () => {
    const pending = job({ id: "rnd_processing", status: "processing", progress: 40 });
    const cancelled = {
      ...pending,
      status: "cancelled",
      completed_at: "2026-06-26T10:00:05Z",
    };
    const fetch = fetches(
      answer({ body: pending }),
      answer({ body: cancelled }),
    );
    const wrapper = await mounted("rnd_processing");

    await cancelButton(wrapper).trigger("click");
    await flushPromises();

    expect(fetch).toHaveBeenCalledTimes(2);
    const [target, init] = fetch.mock.calls[1];
    expect(target).toBe("/v1/render-jobs/rnd_processing");
    expect(init.method).toBe("DELETE");
    expect(wrapper.find("[role='status']").text()).toContain(
      "Cancelled rnd_processing. The server now reports cancelled.",
    );
    expect(fields(wrapper).Status).toBe("cancelled");
    expect(fields(wrapper).Completed).toBe("2026-06-26T10:00:05Z");
    expect(fields(wrapper).Output).toBe("None yet");
    expect(cancelButton(wrapper)).toBeUndefined();
  });

  it("offers Cancel only for queued and processing jobs", async () => {
    for (const status of ["queued", "processing", "completed", "failed", "cancelled"]) {
      fetches(answer({ body: job({ status }) }));
      const wrapper = await mounted();
      expect(Boolean(cancelButton(wrapper)), status).toBe(
        ["queued", "processing"].includes(status),
      );
      wrapper.unmount();
    }
  });

  it("shows the error a failed job carries and offers no download or Cancel", async () => {
    fetches(
      answer({
        body: job({
          id: "rnd_failed",
          status: "failed",
          progress: 35,
          completed_at: "2026-06-26T10:00:05Z",
          error: {
            type: "https://openlabelserver.org/errors/render-failed",
            message: "The label could not be rendered.",
            detail: "Object title lies outside the page.",
          },
        }),
      }),
    );
    const wrapper = await mounted("rnd_failed");

    expect(fields(wrapper).Status).toBe("failed");
    expect(fields(wrapper).Failure).toBe(
      "The label could not be rendered. Object title lies outside the page.",
    );
    expect(fields(wrapper).Output).toBe("None yet");
    expect(wrapper.find(".render-job__fields a").exists()).toBe(false);
    expect(cancelButton(wrapper)).toBeUndefined();
  });

  it("shows the reason the server gave when it refuses a cancel", async () => {
    const detail = 'The render job "rnd_q" has already finished.';
    fetches(
      answer({ body: job({ id: "rnd_q" }) }),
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
    const wrapper = await mounted("rnd_q");

    await cancelButton(wrapper).trigger("click");
    await flushPromises();

    expect(wrapper.find("[role='alert']").text()).toContain(detail);
    expect(fields(wrapper).Status).toBe("queued");
    expect(wrapper.find("[role='status']").exists()).toBe(false);
    expect(cancelButton(wrapper)).toBeDefined();
  });

  it("shows the reason the job could not be read, and reads it again on Refresh", async () => {
    const detail = "The render queue is not running.";
    const fetch = fetches(
      answer({
        status: 503,
        type: "application/problem+json",
        body: {
          type: "https://openlabelserver.org/errors/service-unavailable",
          title: "Service Unavailable",
          status: 503,
          detail,
          errors: [{ field: "job_id", message: "the job could not be read" }],
        },
      }),
      answer({ body: job({ status: "completed", progress: 100 }) }),
    );
    const wrapper = await mounted();

    expect(wrapper.find("[role='alert']").text()).toContain(detail);
    expect(wrapper.find("[role='alert']").text()).toContain("job_id");
    expect(wrapper.find("[role='alert']").text()).toContain("the job could not be read");
    expect(wrapper.find(".render-job__fields").exists()).toBe(false);

    const refresh = wrapper.findAll("button").find((button) => button.text() === "Refresh");
    await refresh.trigger("click");
    await flushPromises();

    expect(fetch.mock.calls.map(([target]) => target)).toEqual([
      "/v1/render-jobs/rnd_7f3a9b2c",
      "/v1/render-jobs/rnd_7f3a9b2c",
    ]);
    expect(wrapper.find("[role='alert']").exists()).toBe(false);
    expect(fields(wrapper).Status).toBe("completed");
  });

  it("reads a pending job again until it finishes and then stops", async () => {
    const fetch = fetches(
      answer({ body: job({ status: "queued", progress: 0 }) }),
      answer({ body: job({ status: "processing", progress: 45 }) }),
      answer({
        body: job({
          status: "completed",
          progress: 100,
          completed_at: "2026-06-26T10:00:05Z",
        }),
      }),
    );
    const wrapper = await mounted();

    expect(fetch).toHaveBeenCalledTimes(1);
    expect(fields(wrapper).Status).toBe("queued");

    await advance();
    expect(fetch.mock.calls[1][0]).toBe("/v1/render-jobs/rnd_7f3a9b2c");
    expect(fields(wrapper).Status).toBe("processing");
    expect(fields(wrapper).Progress).toBe("45%");
    expect(cancelButton(wrapper)).toBeDefined();

    await advance();
    expect(fetch.mock.calls[2][0]).toBe("/v1/render-jobs/rnd_7f3a9b2c");
    expect(fields(wrapper).Status).toBe("completed");
    expect(fields(wrapper).Progress).toBe("100%");
    expect(fields(wrapper).Completed).toBe("2026-06-26T10:00:05Z");
    expect(cancelButton(wrapper)).toBeUndefined();

    await advance();
    expect(fetch).toHaveBeenCalledTimes(3);
  });

  it("keeps the fields on screen while an automatic read is on its way", async () => {
    let finish;
    const fetch = vi.fn();
    fetch.mockResolvedValueOnce(answer({ body: job({ status: "processing", progress: 20 }) }));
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
    expect(fields(wrapper).Status).toBe("processing");
    expect(wrapper.text()).not.toContain("Reading the render job…");

    finish(answer({ body: job({ status: "completed", progress: 100 }) }));
    await flushPromises();
    expect(fields(wrapper).Status).toBe("completed");
  });

  it("stops reading a pending job when the page is left", async () => {
    const fetch = fetches(
      answer({ body: job() }),
      answer({ body: job({ status: "processing" }) }),
    );
    const wrapper = await mounted();

    wrapper.unmount();
    await advance();

    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("stops automatic reads when a pending read fails and shows the reason", async () => {
    const detail = "The render queue is not running.";
    const fetch = fetches(
      answer({ body: job({ status: "processing", progress: 30 }) }),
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
    expect(wrapper.find(".render-job__fields").exists()).toBe(false);

    await advance();
    expect(fetch).toHaveBeenCalledTimes(2);
  });
});
