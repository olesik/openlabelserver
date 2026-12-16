import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { routes } from "../src/router/index.js";
import PrintersView from "../src/views/PrintersView.vue";

function page(printers, { index = 1, count = printers.length, pages = 1 } = {}) {
  return {
    object: "list",
    data: printers,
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

// One Printer resource as API §8.9 and OpenAPI's Printer schema describe it.
function printer(overrides = {}) {
  return {
    id: "cups-a",
    object: "printer",
    identifier: "cups-a",
    name: "Front desk",
    state: "idle",
    connection: "cups",
    model: "Zebra ZD421",
    is_accepting_jobs: true,
    created_at: "2026-06-26T10:00:00Z",
    ...overrides,
  };
}

// One PrinterCapabilities document as API §8.9 publishes it.
function capabilities(overrides = {}) {
  return {
    printer_id: "cups-a",
    media_sizes: [
      { name: "iso_a4_210x297mm", width_mm: 210, height_mm: 297 },
      { name: "na_letter_8.5x11in", width_mm: 215.9, height_mm: 279.4 },
    ],
    resolutions: [203, 300],
    color_supported: true,
    duplex_supported: false,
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

/** One button on screen, found by the words on it. */
function button(wrapper, text) {
  return wrapper.findAll("button").find((candidate) => candidate.text() === text);
}

async function mounted() {
  const router = createRouter({ history: createMemoryHistory(), routes });
  await router.push("/printers");
  await router.isReady();
  const wrapper = mount(PrintersView, { global: { plugins: [router] } });
  await flushPromises();
  return wrapper;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the printers screen", () => {
  it("lists the discovered printers a page holds with their metadata", async () => {
    const fetch = fetches(answer({ body: page([printer()]) }));
    const wrapper = await mounted();

    expect(fetch).toHaveBeenCalledTimes(1);
    expect(fetch.mock.calls[0][0]).toBe("/v1/printers?page=1");

    const cells = wrapper.find("tbody tr").findAll("td").map((cell) => cell.text());
    expect(cells[0]).toBe("Front desk");
    expect(cells[1]).toBe("cups-a");
    expect(cells[2]).toBe("idle");
    expect(cells[3]).toBe("Zebra ZD421");
    expect(cells[4]).toBe("cups");
    expect(cells[5]).toBe("Yes");
    expect(cells[6]).toBe("2026-06-26T10:00:00Z");
    expect(wrapper.text()).toContain("1 printer.");
  });

  it("shows a dash for every field the resource leaves out", async () => {
    fetches(
      answer({
        body: page([
          {
            id: "cups-b",
            object: "printer",
            identifier: "cups-b",
            name: "Back office",
            state: "unknown",
            is_accepting_jobs: false,
          },
        ]),
      }),
    );
    const wrapper = await mounted();

    const cells = wrapper.find("tbody tr").findAll("td").map((cell) => cell.text());
    expect(cells[0]).toBe("Back office");
    expect(cells[1]).toBe("cups-b");
    expect(cells[2]).toBe("unknown");
    expect(cells[3]).toBe("—");
    expect(cells[4]).toBe("—");
    expect(cells[5]).toBe("No");
    expect(cells[6]).toBe("—");
  });

  it("shows the make and the model when the resource states both", async () => {
    fetches(answer({ body: page([printer({ make: "Zebra", model: "ZD421" })]) }));
    const wrapper = await mounted();

    expect(wrapper.find("thead").text()).toContain("Make and model");
    expect(wrapper.find("tbody tr").findAll("td")[3].text()).toBe("Zebra ZD421");
  });

  it("says so when the server holds no printer", async () => {
    fetches(answer({ body: page([]) }));
    const wrapper = await mounted();

    expect(wrapper.text()).toContain(
      "No printers yet. Discover printers to find the queues the CUPS server reports.",
    );
    expect(wrapper.find("table").exists()).toBe(false);
    expect(wrapper.find(".printers__pager").exists()).toBe(false);
  });

  it("reads one page at a time and says which page it shows", async () => {
    const fetch = fetches(
      answer({ body: page([printer({ identifier: "cups-a" })], { count: 45, pages: 3 }) }),
      answer({
        body: page([printer({ identifier: "cups-b", id: "cups-b" })], {
          index: 2,
          count: 45,
          pages: 3,
        }),
      }),
    );
    const wrapper = await mounted();
    const buttons = () =>
      wrapper.findAll(".printers__pager button").map((candidate) => ({
        text: candidate.text(),
        disabled: candidate.attributes("disabled") !== undefined,
      }));

    expect(wrapper.text()).toContain("45 printers");
    expect(wrapper.text()).toContain("Page 1 of 3");
    expect(buttons()).toEqual([
      { text: "Previous", disabled: true },
      { text: "Next", disabled: false },
    ]);

    await wrapper.findAll(".printers__pager button")[1].trigger("click");
    await flushPromises();

    expect(fetch.mock.calls[1][0]).toBe("/v1/printers?page=2");
    expect(wrapper.find("tbody tr").text()).toContain("cups-b");
    expect(wrapper.text()).toContain("Page 2 of 3");
    expect(buttons()[0]).toEqual({ text: "Previous", disabled: false });
  });

  it("says a page holds no printer when an earlier page does", async () => {
    fetches(answer({ body: page([], { count: 21, pages: 2, index: 2 }) }));
    const wrapper = await mounted();

    expect(wrapper.text()).toContain("This page holds no printer.");
    expect(wrapper.text()).not.toContain("No printers yet.");
  });

  it("refreshes discovery through POST /v1/printers/discover and reads the page again", async () => {
    const fetch = fetches(
      answer({ body: page([]) }),
      answer({
        body: {
          discovered: 2,
          added: [printer()],
          removed: ["cups-old"],
        },
      }),
      answer({ body: page([printer()]) }),
    );
    const wrapper = await mounted();

    await button(wrapper, "Discover printers").trigger("click");
    await flushPromises();

    expect(fetch.mock.calls[1][0]).toBe("/v1/printers/discover");
    expect(fetch.mock.calls[1][1].method).toBe("POST");
    expect(wrapper.find(".printers__done").text()).toBe(
      "Discovery found 2 queues. Added: cups-a. Removed: cups-old.",
    );
    expect(fetch.mock.calls[2][0]).toBe("/v1/printers?page=1");
    expect(wrapper.find("tbody tr").text()).toContain("cups-a");
  });

  it("states a discovery pass that added and removed no printer", async () => {
    const fetch = fetches(
      answer({ body: page([]) }),
      answer({ body: { discovered: 1, added: [], removed: [] } }),
      answer({ body: page([]) }),
    );
    const wrapper = await mounted();

    await button(wrapper, "Discover printers").trigger("click");
    await flushPromises();

    expect(fetch).toHaveBeenCalledTimes(3);
    expect(wrapper.find(".printers__done").text()).toBe(
      "Discovery found 1 queue. Added no printer. Removed no printer.",
    );
  });

  it("shows the server's reason when discovery is refused and keeps the rows", async () => {
    fetches(
      answer({ body: page([printer()]) }),
      answer({
        status: 503,
        type: "application/problem+json",
        body: {
          type: "https://openlabelserver.org/errors/service-unavailable",
          title: "Service Unavailable",
          status: 503,
          detail: "Printer discovery could not ask the CUPS server: connection refused",
        },
      }),
    );
    const wrapper = await mounted();

    await button(wrapper, "Discover printers").trigger("click");
    await flushPromises();

    expect(wrapper.find(".printers__problem").text()).toContain(
      "Printer discovery could not ask the CUPS server: connection refused",
    );
    expect(wrapper.find("tbody tr").text()).toContain("cups-a");
    expect(wrapper.find(".printers__done").exists()).toBe(false);
  });

  it("reads a printer's capabilities and shows the media sizes and options", async () => {
    const fetch = fetches(
      answer({ body: page([printer()]) }),
      answer({ body: capabilities() }),
    );
    const wrapper = await mounted();

    await wrapper.find("tbody tr").find("button").trigger("click");
    await flushPromises();

    expect(fetch.mock.calls[1][0]).toBe("/v1/printers/cups-a/capabilities");
    expect(wrapper.find(".printers__capabilities h2").text()).toBe(
      "Capabilities of Front desk",
    );
    const rows = wrapper
      .findAll(".printers__media tbody tr")
      .map((row) => row.findAll("td").map((cell) => cell.text()));
    expect(rows).toEqual([
      ["iso_a4_210x297mm", "210 × 297 mm"],
      ["na_letter_8.5x11in", "215.9 × 279.4 mm"],
    ]);
    expect(wrapper.find(".printers__resolutions").text()).toBe("203, 300 dpi");
    expect(wrapper.find(".printers__color").text()).toBe("Yes");
    expect(wrapper.find(".printers__duplex").text()).toBe("No");
  });

  it("shows a dash for a capability the printer never reported", async () => {
    fetches(
      answer({ body: page([printer()]) }),
      answer({ body: { printer_id: "cups-a" } }),
    );
    const wrapper = await mounted();

    await wrapper.find("tbody tr").find("button").trigger("click");
    await flushPromises();

    expect(wrapper.text()).toContain("The printer reports no media size.");
    expect(wrapper.find(".printers__media").exists()).toBe(false);
    expect(wrapper.find(".printers__resolutions").text()).toBe("—");
    expect(wrapper.find(".printers__color").text()).toBe("—");
    expect(wrapper.find(".printers__duplex").text()).toBe("—");
  });

  it("shows one missing side of a media size as a dash", async () => {
    fetches(
      answer({ body: page([printer()]) }),
      answer({
        body: capabilities({
          media_sizes: [{ name: "a4" }, { name: "wide", width_mm: 100 }],
        }),
      }),
    );
    const wrapper = await mounted();

    await wrapper.find("tbody tr").find("button").trigger("click");
    await flushPromises();

    const rows = wrapper
      .findAll(".printers__media tbody tr")
      .map((row) => row.findAll("td").map((cell) => cell.text()));
    expect(rows).toEqual([
      ["a4", "—"],
      ["wide", "100 × — mm"],
    ]);
  });

  it("shows the server's reason when a capabilities read is refused", async () => {
    fetches(
      answer({ body: page([printer()]) }),
      answer({
        status: 404,
        type: "application/problem+json",
        body: {
          type: "https://openlabelserver.org/errors/not-found",
          title: "Not Found",
          status: 404,
          detail: "The printer cups-a is not in the catalog.",
        },
      }),
    );
    const wrapper = await mounted();

    await wrapper.find("tbody tr").find("button").trigger("click");
    await flushPromises();

    expect(wrapper.find(".printers__problem").text()).toContain(
      "The printer cups-a is not in the catalog.",
    );
    expect(wrapper.find(".printers__capabilities").exists()).toBe(true);
  });

  it("closes the capabilities panel", async () => {
    fetches(
      answer({ body: page([printer()]) }),
      answer({ body: capabilities() }),
    );
    const wrapper = await mounted();

    await wrapper.find("tbody tr").find("button").trigger("click");
    await flushPromises();
    expect(wrapper.find(".printers__capabilities").exists()).toBe(true);

    await button(wrapper, "Close").trigger("click");
    expect(wrapper.find(".printers__capabilities").exists()).toBe(false);
  });

  it("shows the problem document and its field errors when the list read fails, until Refresh", async () => {
    const fetch = fetches(
      answer({
        status: 400,
        type: "application/problem+json",
        body: {
          type: "https://openlabelserver.org/errors/bad-request",
          title: "Bad Request",
          status: 400,
          detail: "The page value is not valid.",
          errors: [{ field: "page", message: "must be a whole number of at least 1" }],
        },
      }),
      answer({ body: page([printer()]) }),
    );
    const wrapper = await mounted();

    expect(wrapper.find(".printers__problem").text()).toContain("The page value is not valid.");
    expect(wrapper.find(".printers__problem").text()).toContain("page");
    expect(wrapper.find(".printers__problem").text()).toContain(
      "must be a whole number of at least 1",
    );
    expect(wrapper.find("table").exists()).toBe(false);

    await button(wrapper, "Refresh").trigger("click");
    await flushPromises();

    expect(fetch.mock.calls[1][0]).toBe("/v1/printers?page=1");
    expect(wrapper.find(".printers__problem").exists()).toBe(false);
    expect(wrapper.find("tbody tr").text()).toContain("cups-a");
  });
});
