import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { routes } from "../src/router/index.js";
import LibraryView from "../src/views/LibraryView.vue";

function page(templates, { index = 1, count = templates.length, pages = 1 } = {}) {
  return {
    object: "list",
    data: templates,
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

function document(overrides = {}) {
  return {
    renderspec: "1.0",
    id: "shipping-label",
    name: "Shipping label",
    page: { width: 100, height: 60 },
    layers: [
      {
        id: "background",
        name: "Background",
        objects: [{ id: "frame", type: "rect", x: 0, y: 0, width: 100, height: 60 }],
      },
      {
        id: "content",
        name: "Content",
        objects: [
          { id: "title", type: "text", x: 5, y: 5, content: "OpenLabel" },
          {
            id: "codes",
            type: "group",
            x: 0,
            y: 0,
            objects: [
              { id: "shipping.barcode", type: "barcode", x: 5, y: 30, content: "ABC-123" },
            ],
          },
        ],
      },
    ],
    ...overrides,
  };
}

function template(overrides = {}) {
  return {
    id: "shipping-label",
    object: "template",
    created_at: "2026-06-26T10:00:00Z",
    updated_at: "2026-06-27T11:30:00Z",
    document: document(),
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
  await router.push("/library");
  await router.isReady();
  const wrapper = mount(LibraryView, { global: { plugins: [router] } });
  await flushPromises();
  return wrapper;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the library screen", () => {
  it("lists the templates a page holds and links each to the editor", async () => {
    const fetch = fetches(answer({ body: page([template()]) }));
    const wrapper = await mounted();

    expect(fetch).toHaveBeenCalledTimes(1);
    expect(fetch.mock.calls[0][0]).toBe("/v1/templates?page=1");

    const row = wrapper.find("tbody tr");
    const cells = row.findAll("td").map((cell) => cell.text());
    expect(cells[0]).toBe("Shipping label");
    expect(cells[1]).toBe("shipping-label");
    expect(cells[2]).toBe("100 × 60 mm");
    // Every object, the group and its child included, is counted.
    expect(cells[3]).toBe("4");
    expect(cells[4]).toBe("2026-06-27T11:30:00Z");

    const link = row.find("a");
    expect(link.text()).toBe("Open");
    expect(link.attributes("href")).toBe("/editor?template=shipping-label");
    expect(wrapper.text()).toContain("1 template.");
  });

  it("says so when the server stores no template", async () => {
    fetches(answer({ body: page([]) }));
    const wrapper = await mounted();

    expect(wrapper.text()).toContain(
      "No templates yet. The editor stores a new one from the document it holds.",
    );
    expect(wrapper.find("table").exists()).toBe(false);
  });

  it("reads one page at a time and says which page it shows", async () => {
    const fetch = fetches(
      answer({ body: page([template({ id: "a" })], { count: 45, pages: 3 }) }),
      answer({
        body: page([template({ id: "b" })], { index: 2, count: 45, pages: 3 }),
      }),
    );
    const wrapper = await mounted();
    const pager = () =>
      wrapper.findAll(".library__pager button").map((button) => ({
        text: button.text(),
        disabled: button.attributes("disabled") !== undefined,
      }));

    expect(wrapper.text()).toContain("45 templates");
    expect(wrapper.text()).toContain("Page 1 of 3");
    expect(pager()).toEqual([
      { text: "Previous", disabled: true },
      { text: "Next", disabled: false },
    ]);

    await wrapper.findAll(".library__pager button")[1].trigger("click");
    await flushPromises();

    expect(fetch.mock.calls[1][0]).toBe("/v1/templates?page=2");
    expect(wrapper.find("tbody tr").text()).toContain("b");
    expect(wrapper.text()).toContain("Page 2 of 3");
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
          detail: "The catalog is not reachable.",
        },
      }),
      answer({ body: page([template()]) }),
    );
    const wrapper = await mounted();

    expect(wrapper.find("[role='alert']").text()).toContain(
      "The catalog is not reachable.",
    );

    await wrapper.findAll("button").find((button) => button.text() === "Refresh").trigger("click");
    await flushPromises();

    expect(fetch).toHaveBeenCalledTimes(2);
    expect(wrapper.find("[role='alert']").exists()).toBe(false);
    expect(wrapper.find("tbody tr").text()).toContain("Shipping label");
  });

  it("shows a template whose document has no page without guessing one", async () => {
    fetches(
      answer({
        body: page([template({ document: document({ page: undefined }) })]),
      }),
    );
    const wrapper = await mounted();

    expect(wrapper.find("tbody tr").text()).toContain("—");
  });
});
