import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import JobsView from "../src/views/JobsView.vue";

function page(jobs) {
  return {
    object: "list",
    data: jobs,
    pagination: {
      page: 1,
      page_size: 20,
      total_items: jobs.length,
      total_pages: 1,
      has_next: false,
      has_previous: false,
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
  const wrapper = mount(JobsView);
  await flushPromises();
  return wrapper;
}

afterEach(() => {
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
    expect(rows[0].find("a").exists()).toBe(false);

    expect(rows[1].text()).toContain("completed");
    expect(rows[1].text()).toContain("postscript");
    const link = rows[1].find("a");
    expect(link.attributes("href")).toBe("/v1/render-jobs/rnd_7f3a9b2d/output");
    expect(link.attributes("download")).toBe("rnd_7f3a9b2d.ps");
    expect(wrapper.text()).toContain("2 render jobs");
  });

  it("downloads a completed job through the operation §8.7 publishes when no output_url is given", async () => {
    fetches(answer({ body: page([job({ id: "rnd_9", status: "completed" })]) }));
    const wrapper = await mounted();
    const link = wrapper.find("tbody a");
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
    expect(fetch.mock.calls[2][0]).toBe("/v1/render-jobs");
    expect(wrapper.text()).toContain(`Submitted ${accepted.id} with status queued.`);
    expect(wrapper.find("tbody tr").text()).toContain("completed");
    expect(wrapper.find("tbody a").attributes("href")).toBe(
      `/v1/render-jobs/${accepted.id}/output`,
    );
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
});
