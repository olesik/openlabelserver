import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import PreviewView from "../src/views/PreviewView.vue";

// The poll the screen waits on, as `PreviewView.vue` sets it.
const POLL_MS = 500;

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

function answer({ status = 200, body = null, type = "application/json", file = null } = {}) {
  const text = file === null && body !== null ? JSON.stringify(body) : "";
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: "",
    headers: {
      get: (name) => (name.toLowerCase() === "content-type" ? type : null),
    },
    text: async () => text,
    blob: async () => new Blob([file ?? ""], { type }),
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

async function submit(wrapper, template = "shipping-label", format = "pdf") {
  await wrapper.find("input[name='template_id']").setValue(template);
  await wrapper.find("select[name='format']").setValue(format);
  await wrapper.find("form").trigger("submit");
  await flushPromises();
}

async function advance(ms = POLL_MS) {
  await vi.advanceTimersByTimeAsync(ms);
  await flushPromises();
}

beforeEach(() => {
  // `setImmediate` stays real, so `flushPromises` still settles while the
  // screen's poll interval is the only faked timer.
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  URL.createObjectURL = vi.fn(() => "blob:preview");
  URL.revokeObjectURL = vi.fn();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  delete URL.createObjectURL;
  delete URL.revokeObjectURL;
});

describe("the preview screen", () => {
  it("submits a render job, follows it and shows the file it rendered", async () => {
    const fetch = fetches(
      answer({ status: 202, body: job() }),
      answer({ body: job({ status: "processing" }) }),
      answer({ body: job({ status: "completed" }) }),
      answer({ type: "application/pdf", file: "%PDF-1.7" }),
    );
    const wrapper = mount(PreviewView);

    await submit(wrapper);
    await advance();
    await advance();

    expect(fetch).toHaveBeenCalledTimes(4);
    const [target, init] = fetch.mock.calls[0];
    expect(target).toBe("/v1/render-jobs");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({
      template_id: "shipping-label",
      output: { format: "pdf" },
    });
    expect(fetch.mock.calls[1][0]).toBe("/v1/render-jobs/rnd_7f3a9b2c");
    expect(fetch.mock.calls[2][0]).toBe("/v1/render-jobs/rnd_7f3a9b2c");
    expect(fetch.mock.calls[3][0]).toBe("/v1/render-jobs/rnd_7f3a9b2c/output");
    expect(fetch.mock.calls[3][1].headers.accept).toContain("application/pdf");

    expect(wrapper.text()).toContain("Job rnd_7f3a9b2c is completed.");
    const frame = wrapper.find("iframe");
    expect(frame.attributes("src")).toBe("blob:preview");
    const link = wrapper.find("a");
    expect(link.attributes("href")).toBe("blob:preview");
    expect(link.attributes("download")).toBe("rnd_7f3a9b2c.pdf");
  });

  it("reads a job that is already complete without polling", async () => {
    const fetch = fetches(
      answer({ status: 202, body: job({ status: "completed" }) }),
      answer({ type: "application/pdf", file: "%PDF-1.7" }),
    );
    const wrapper = mount(PreviewView);

    await submit(wrapper);

    expect(fetch).toHaveBeenCalledTimes(2);
    expect(fetch.mock.calls[1][0]).toBe("/v1/render-jobs/rnd_7f3a9b2c/output");
    expect(wrapper.find("iframe").exists()).toBe(true);
  });

  it("asks for the file at the output_url the job published", async () => {
    const fetch = fetches(
      answer({
        status: 202,
        body: job({ status: "completed", output_url: "/v1/render-jobs/rnd_7f3a9b2c/output" }),
      }),
      answer({ type: "application/pdf", file: "%PDF-1.7" }),
    );
    const wrapper = mount(PreviewView);

    await submit(wrapper);

    expect(fetch.mock.calls[1][0]).toBe("/v1/render-jobs/rnd_7f3a9b2c/output");
    expect(wrapper.find("iframe").exists()).toBe(true);
  });

  it("shows the error a failed job carries and shows no file", async () => {
    const fetch = fetches(
      answer({ status: 202, body: job() }),
      answer({
        body: job({
          status: "failed",
          error: {
            type: "https://openlabelserver.org/errors/render-failed",
            message: "The label could not be rendered.",
            detail: "Object shipping.barcode lies outside the page.",
          },
        }),
      }),
    );
    const wrapper = mount(PreviewView);

    await submit(wrapper);
    await advance();

    expect(fetch).toHaveBeenCalledTimes(2);
    const alert = wrapper.find("[role='alert']");
    expect(alert.text()).toContain("The label could not be rendered.");
    expect(alert.text()).toContain("Object shipping.barcode lies outside the page.");
    expect(wrapper.find("iframe").exists()).toBe(false);
  });

  it("shows the reasons the server gave when the submission is rejected", async () => {
    const detail = "Template shipping-label does not exist.";
    const fetch = fetches(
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
    const wrapper = mount(PreviewView);

    await submit(wrapper);

    expect(fetch).toHaveBeenCalledTimes(1);
    const alert = wrapper.find("[role='alert']");
    expect(alert.text()).toContain(detail);
    expect(alert.text()).toContain("must name a stored template");
    expect(wrapper.find("iframe").exists()).toBe(false);
  });

  it("shows the reason when the rendered file cannot be read", async () => {
    const detail = "The job holds no rendered file.";
    fetches(
      answer({ status: 202, body: job({ status: "completed" }) }),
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
    const wrapper = mount(PreviewView);

    await submit(wrapper);

    expect(wrapper.find("[role='alert']").text()).toContain(detail);
    expect(wrapper.find("iframe").exists()).toBe(false);
  });

  it("hands PostScript over to the browser instead of showing it", async () => {
    fetches(
      answer({
        status: 202,
        body: job({ status: "completed", output: { format: "postscript", dpi: 600 } }),
      }),
      answer({ type: "application/postscript", file: "%!PS-Adobe-3.0" }),
    );
    const wrapper = mount(PreviewView);

    await submit(wrapper, "shipping-label", "postscript");

    expect(wrapper.find("iframe").exists()).toBe(false);
    expect(wrapper.text()).toContain("application/postscript");
    const link = wrapper.find("a");
    expect(link.attributes("download")).toBe("rnd_7f3a9b2c.ps");
    expect(link.attributes("href")).toBe("blob:preview");
  });

  it("stops following the job when the screen is unmounted", async () => {
    const fetch = fetches(
      answer({ status: 202, body: job() }),
      answer({ body: job({ status: "processing" }) }),
    );
    const wrapper = mount(PreviewView);

    await submit(wrapper);
    await advance();
    expect(fetch).toHaveBeenCalledTimes(2);

    wrapper.unmount();
    await advance();

    expect(fetch).toHaveBeenCalledTimes(2);
    expect(URL.revokeObjectURL).not.toHaveBeenCalled();
  });
});
