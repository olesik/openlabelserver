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

/** Choose a file in the import form, as the reader does. */
async function chooseTemplateFile(wrapper, file) {
  const input = wrapper.find("input[name='template_file']");
  Object.defineProperty(input.element, "files", { value: [file], configurable: true });
  await input.trigger("change");
}

/** One button of the only row on screen, found by the words on it. */
function rowButton(wrapper, text) {
  return wrapper.find("tbody tr").findAll("button").find((button) => button.text() === text);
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
  vi.restoreAllMocks();
  delete URL.createObjectURL;
  delete URL.revokeObjectURL;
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

  it("exports a stored template's document as JSON through GET /v1/templates/{id}", async () => {
    URL.createObjectURL = vi.fn(() => "blob:template");
    URL.revokeObjectURL = vi.fn();
    const opened = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function () {
      opened.push({ href: this.getAttribute("href"), download: this.download });
    });
    const fetch = fetches(answer({ body: page([template()]) }), answer({ body: template() }));
    const wrapper = await mounted();

    await rowButton(wrapper, "Export JSON").trigger("click");
    await flushPromises();
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(fetch.mock.calls[1][0]).toBe("/v1/templates/shipping-label");
    expect(fetch.mock.calls[1][1].method).toBe("GET");
    expect(opened).toEqual([{ href: "blob:template", download: "shipping-label.json" }]);

    const blob = URL.createObjectURL.mock.calls[0][0];
    expect(blob.type).toBe("application/json");
    const text = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(reader.error);
      reader.readAsText(blob);
    });
    expect(text.endsWith("\n")).toBe(true);
    expect(JSON.parse(text)).toEqual(document());
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:template");
    expect(wrapper.find(".library__problem").exists()).toBe(false);
  });

  it("shows the server's reason when an export read fails and downloads nothing", async () => {
    URL.createObjectURL = vi.fn();
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const fetch = fetches(
      answer({ body: page([template()]) }),
      answer({
        status: 404,
        type: "application/problem+json",
        body: {
          type: "https://openlabelserver.org/errors/not-found",
          title: "Not Found",
          status: 404,
          detail: "The template shipping-label is not stored.",
        },
      }),
    );
    const wrapper = await mounted();

    await rowButton(wrapper, "Export JSON").trigger("click");
    await flushPromises();

    expect(fetch).toHaveBeenCalledTimes(2);
    expect(wrapper.find(".library__problem").text()).toContain(
      "The template shipping-label is not stored.",
    );
    expect(URL.createObjectURL).not.toHaveBeenCalled();
    expect(click).not.toHaveBeenCalled();
    expect(wrapper.find("tbody tr").text()).toContain("Shipping label");
  });

  it("imports a JSON document through POST /v1/templates and reads page one again", async () => {
    const importedDocument = document({ id: "imported-label", name: "Imported label" });
    const stored = template({ id: "imported-label", document: importedDocument });
    const fetch = fetches(
      answer({ body: page([]) }),
      answer({ status: 201, body: stored }),
      answer({ body: page([stored]) }),
    );
    const wrapper = await mounted();

    const file = new File([JSON.stringify(importedDocument)], "imported-label.json", {
      type: "application/json",
    });
    await chooseTemplateFile(wrapper, file);
    await wrapper.find(".library__import").trigger("submit");
    await flushPromises();

    expect(fetch).toHaveBeenCalledTimes(3);
    expect(fetch.mock.calls[1][0]).toBe("/v1/templates");
    expect(fetch.mock.calls[1][1].method).toBe("POST");
    expect(fetch.mock.calls[1][1].headers["content-type"]).toBe("application/json");
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual(importedDocument);
    expect(fetch.mock.calls[2][0]).toBe("/v1/templates?page=1");
    expect(fetch.mock.calls[2][1].method).toBe("GET");
    expect(wrapper.find(".library__imported").text()).toBe(
      "Imported Imported label as imported-label.",
    );
    expect(wrapper.find("tbody tr").text()).toContain("Imported label");

    // The chosen file is cleared, so a second press asks for a file and sends nothing.
    await wrapper.find(".library__import").trigger("submit");
    await flushPromises();
    expect(fetch).toHaveBeenCalledTimes(3);
    expect(wrapper.find(".library__import-note").text()).toBe(
      "Choose a template JSON file to import.",
    );
  });

  it("shows the server's validation reasons and keeps the chosen file", async () => {
    const invalid = { renderspec: "1.0", id: "bad id" };
    const fetch = fetches(
      answer({ body: page([]) }),
      answer({
        status: 422,
        type: "application/problem+json",
        body: {
          type: "https://openlabelserver.org/errors/validation-error",
          title: "Validation Error",
          status: 422,
          detail: "The RenderSpec document is not valid.",
          errors: [{ field: "id", message: "must match the published pattern" }],
        },
      }),
    );
    const wrapper = await mounted();

    const file = new File([JSON.stringify(invalid)], "bad.json", { type: "application/json" });
    await chooseTemplateFile(wrapper, file);
    await wrapper.find(".library__import").trigger("submit");
    await flushPromises();

    const problem = wrapper.find(".library__problem");
    expect(problem.text()).toContain("The RenderSpec document is not valid.");
    expect(problem.text()).toContain("id: must match the published pattern");
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(fetch.mock.calls[1][0]).toBe("/v1/templates");
    expect(wrapper.find("input[name='template_file']").element.files[0]).toBe(file);
    expect(wrapper.find(".library__imported").exists()).toBe(false);
  });

  it("asks for a JSON file and refuses a file that is not a JSON object", async () => {
    const fetch = fetches(answer({ body: page([]) }));
    const wrapper = await mounted();

    await wrapper.find(".library__import").trigger("submit");
    await flushPromises();
    expect(wrapper.find(".library__import-note").text()).toBe(
      "Choose a template JSON file to import.",
    );

    await chooseTemplateFile(
      wrapper,
      new File(["{not json"], "bad.json", { type: "application/json" }),
    );
    await wrapper.find(".library__import").trigger("submit");
    await flushPromises();
    expect(wrapper.find(".library__import-note").text()).toBe(
      "The chosen file is not valid JSON.",
    );

    await chooseTemplateFile(
      wrapper,
      new File(["[1, 2]"], "list.json", { type: "application/json" }),
    );
    await wrapper.find(".library__import").trigger("submit");
    await flushPromises();
    expect(wrapper.find(".library__import-note").text()).toBe(
      "The chosen file must hold a JSON object.",
    );

    expect(fetch).toHaveBeenCalledTimes(1);
  });
});
