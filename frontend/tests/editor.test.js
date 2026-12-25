import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterView, createMemoryHistory, createRouter } from "vue-router";

import { routes } from "../src/router/index.js";

function renderSpec() {
  return {
    renderspec: "1.0",
    id: "shipping-label",
    name: "Shipping label",
    page: { width: 100, height: 60 },
    layers: [
      {
        id: "background",
        name: "Background",
        objects: [
          {
            id: "frame",
            type: "rect",
            x: 0,
            y: 0,
            width: 100,
            height: 60,
            fill_color: "#ffffff",
          },
        ],
      },
      {
        id: "content",
        name: "Content",
        objects: [
          { id: "title", type: "text", x: 5, y: 5, content: "OpenLabel", font_size: 12 },
          {
            id: "codes",
            type: "group",
            x: 0,
            y: 0,
            objects: [
              {
                id: "shipping.barcode",
                type: "barcode",
                x: 5,
                y: 30,
                content: "ABC-123",
                symbology: "code128",
                width: 40,
                height: 15,
              },
            ],
          },
        ],
      },
    ],
  };
}

/** The fixture document, with the assets its registry names (§8.3). */
function withAssets(...assets) {
  return { ...renderSpec(), assets };
}

/** The fixture document with an image that names one asset of its registry. */
function withImage(assetId, id = "logo-img") {
  const document = withAssets(LOGO);
  document.layers[1].objects.push({
    id,
    type: "image",
    x: 10,
    y: 10,
    asset_id: assetId,
    width: 20,
    height: 10,
  });
  return document;
}

/** The fixture document in stock-grid mode, with the stock it names (§5.2). */
function withStock(stock) {
  return { ...renderSpec(), stock };
}

const SHEET = {
  width: 45,
  height: 20,
  rows: 3,
  columns: 2,
  margin_left: 5,
  margin_top: 4,
  horizontal_pitch: 48,
  vertical_pitch: 24,
};

/** The §6.2 envelope one page of the stored stocks answers (API §8.4). */
function stocksAnswer(data, overrides = {}) {
  return {
    object: "list",
    data,
    pagination: {
      page: 1,
      page_size: 100,
      total_items: data.length,
      total_pages: 1,
      has_next: false,
      has_previous: false,
      ...overrides,
    },
  };
}

// The published Avery 5160 stock (StockSpec §8), as the stocks resource carries it.
const AVERY = {
  id: "avery_5160",
  object: "stock",
  created_at: "2026-06-26T10:00:00Z",
  document: {
    stockspec: "1.0",
    metadata: { id: "avery_5160", name: "Avery 5160" },
    page: { width: 216, height: 279 },
    label: { width: 66.7, height: 25.4, shape: "rounded-rectangle", corner_radius: 2 },
    grid: { rows: 10, columns: 3 },
    margins: { left: 4.8, top: 12.7, right: 4.9, bottom: 12.7 },
    pitch: { horizontal: 69.9, vertical: 25.4 },
  },
};

const ROLL = {
  id: "shipping_4x6",
  object: "stock",
  created_at: "2026-06-26T10:00:00Z",
  document: {
    stockspec: "1.0",
    metadata: { id: "shipping_4x6", name: "Shipping 4x6" },
    page: { width: 101.6, height: 152.4 },
    label: { width: 101.6, height: 152.4 },
    grid: { rows: 1, columns: 1 },
    margins: { left: 0, top: 0 },
    pitch: { horizontal: 101.6, vertical: 152.4 },
  },
};

const LOGO = { id: "logo", type: "svg", source: "assets/logo.svg" };
const MARK = { id: "mark", type: "png", source: "assets/mark.png" };

function template(overrides = {}) {
  return {
    id: "shipping-label",
    object: "template",
    created_at: "2026-06-26T10:00:00Z",
    updated_at: "2026-06-26T10:00:00Z",
    document: renderSpec(),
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

function job(overrides = {}) {
  return {
    id: "rnd_7f3a9b2c",
    object: "render_job",
    created_at: "2026-06-26T10:00:00Z",
    status: "queued",
    output: { format: "pdf", dpi: 300 },
    ...overrides,
  };
}

/** The poll the screen waits on, as `EditorView.vue` sets it. */
const POLL_MS = 500;

async function advance(ms = POLL_MS) {
  await vi.advanceTimersByTimeAsync(ms);
  await flushPromises();
}

function fetches(...responses) {
  const fetch = vi.fn();
  for (const response of responses) {
    fetch.mockResolvedValueOnce(response);
  }
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

/**
 * The editor mounted at a router path, because a link from the Library reaches
 * it as `/editor?template=<id>` and the screen reads that query.
 */
/**
 * The editor mounted through the router, so its route guards are the router's
 * own. The router goes back to the caller, so a test can ask it to leave.
 */
async function mountedRoute(path = "/editor") {
  const router = createRouter({ history: createMemoryHistory(), routes });
  await router.push(path);
  await router.isReady();
  const wrapper = mount(RouterView, { global: { plugins: [router] } });
  await flushPromises();
  return { wrapper, router };
}

async function mounted(path = "/editor") {
  return (await mountedRoute(path)).wrapper;
}

async function open(wrapper, id = "shipping-label") {
  await wrapper.find("input[name='template_id']").setValue(id);
  await wrapper.find("form").trigger("submit");
  await flushPromises();
}

async function startBlank(wrapper, id, name) {
  await wrapper.find("input[name='blank_id']").setValue(id);
  await wrapper.find("input[name='blank_name']").setValue(name);
  await wrapper.find(".editor__blank").trigger("submit");
  await flushPromises();
}

function button(wrapper, label) {
  return wrapper.findAll("button").find((found) => found.text() === label);
}

function stubPageSize(wrapper) {
  // jsdom lays nothing out, so the canvas is given the size a browser would
  // report for a page 100 mm wide on an 800-pixel-wide element.
  const svg = wrapper.find(".editor__page").element;
  svg.getBoundingClientRect = () => ({
    x: 0,
    y: 0,
    left: 0,
    top: 0,
    right: 800,
    bottom: 500,
    width: 800,
    height: 500,
  });
  return svg;
}

async function dragFigure(wrapper, path, from, to) {
  stubPageSize(wrapper);
  const shape = figure(wrapper, path);
  await shape.trigger("pointerdown", { clientX: from[0], clientY: from[1], pointerId: 1 });
  await shape.trigger("pointermove", { clientX: to[0], clientY: to[1], pointerId: 1 });
  await shape.trigger("pointerup", { clientX: to[0], clientY: to[1], pointerId: 1 });
  await flushPromises();
}

/**
 * Select a shape, then drag one of the handles it draws, as a browser does: the
 * handles are drawn only for the selected object.
 */
async function handleFigure(wrapper, path, handle, from, to) {
  stubPageSize(wrapper);
  // The handles are drawn only for the selected object, and the click a finished
  // handle drag already swallowed selects nothing, so the press is offered twice.
  await figure(wrapper, path).trigger("click");
  await flushPromises();
  if (!figure(wrapper, path).find(handle).exists()) {
    await figure(wrapper, path).trigger("click");
    await flushPromises();
  }
  const element = figure(wrapper, path).find(handle);
  await element.trigger("pointerdown", { clientX: from[0], clientY: from[1], pointerId: 1 });
  await element.trigger("pointermove", { clientX: to[0], clientY: to[1], pointerId: 1 });
  await element.trigger("pointerup", { clientX: to[0], clientY: to[1], pointerId: 1 });
  await flushPromises();
}

/** Drag the resize handle at the bottom-right corner of a shape's box. */
async function resizeFigure(wrapper, path, from, to) {
  return handleFigure(wrapper, path, ".editor__resize", from, to);
}

function figure(wrapper, path) {
  return wrapper
    .findAll(".editor__figure")
    .find((shape) => shape.attributes("data-path") === path);
}

function objectButton(wrapper, id) {
  return wrapper
    .findAll(".editor__object")
    .find((button) => button.text().includes(id));
}

async function selectObject(wrapper, id) {
  await objectButton(wrapper, id).trigger("click");
  await flushPromises();
}

/** The row of one asset in the Assets section, found by its registry id. */
function assetRow(wrapper, id) {
  return wrapper
    .findAll(".editor__asset")
    .find((row) => row.find("strong").text() === id);
}

/** Add one asset entry to the document's registry through the form (§7.2). */
async function addAssetEntry(wrapper, id, type, source) {
  await wrapper.find("input[name='asset_registry_id']").setValue(id);
  await wrapper.find("select[name='asset_registry_type']").setValue(type);
  await wrapper.find("input[name='asset_source']").setValue(source);
  await wrapper.find(".editor__asset-add").trigger("submit");
  await flushPromises();
}

/** The row of one font family in the Fonts section, found by its family name. */
function fontRow(wrapper, family) {
  return wrapper
    .findAll(".editor__font")
    .find((row) => row.find("strong").text() === family);
}

/** Add one font variant to the document's registry through the form (§7.1). */
async function addFontEntry(wrapper, family, style, weight, source) {
  await wrapper.find("input[name='font_registry_family']").setValue(family);
  await wrapper.find("select[name='font_registry_style']").setValue(style);
  await wrapper.find("select[name='font_registry_weight']").setValue(weight);
  await wrapper.find("input[name='font_registry_source']").setValue(source);
  await wrapper.find(".editor__font-add").trigger("submit");
  await flushPromises();
}

/** Remove one variant of a font family through its button in the Fonts section. */
async function dropFontVariant(wrapper, family, index) {
  const buttons = fontRow(wrapper, family).findAll(".editor__font-variant button");
  await buttons[index].trigger("click");
  await flushPromises();
}

/** Fill the upload form with a registry id and a file, then submit it. */
async function uploadAsset(wrapper, id, file) {
  await wrapper.find("input[name='asset_upload_id']").setValue(id);
  if (file) {
    const input = wrapper.find("input[name='asset_file']");
    Object.defineProperty(input.element, "files", { value: [file], configurable: true });
    await input.trigger("change");
  }
  await wrapper.find(".editor__asset-upload").trigger("submit");
  await flushPromises();
}

/** Move the selected object into the layer or group the panel's field names. */
async function moveInto(wrapper, place) {
  await wrapper.find("select[name='move_parent']").setValue(place);
  await flushPromises();
}

/** The place paths the Move to field offers, its empty choice first. */
function placeOptions(wrapper) {
  return wrapper
    .find("select[name='move_parent']")
    .findAll("option")
    .map((option) => option.attributes("value"));
}

async function press(wrapper, label) {
  await wrapper.findAll("button").find((button) => button.text() === label).trigger("click");
  await flushPromises();
}

/** The outline button of one layer, found by the name it shows. */
function layerButton(wrapper, name) {
  return wrapper
    .findAll(".editor__layer-name")
    .find((button) => button.find("strong").text() === name);
}

async function selectLayer(wrapper, name) {
  await layerButton(wrapper, name).trigger("click");
  await flushPromises();
}

/** Make one `transforms` entry from the panel's form, as the reader does. */
async function addTransform(wrapper, type, values = {}) {
  await wrapper.find("select[name='transform_type']").setValue(type);
  await flushPromises();
  for (const [name, value] of Object.entries(values)) {
    await wrapper.find(`input[name='transform_${name}']`).setValue(value);
  }
  await wrapper.find(".editor__transform-add").trigger("submit");
  await flushPromises();
}

async function createCopy(wrapper, id, name) {
  await wrapper.find("input[name='new_id']").setValue(id);
  if (name !== undefined) {
    await wrapper.find("input[name='new_name']").setValue(name);
  }
  await wrapper.find(".editor__create").trigger("submit");
  await flushPromises();
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

// Each test starts with no browser-stored draft, so a draft an earlier test left
// is never offered to the next one.
beforeEach(() => {
  window.localStorage.clear();
});

describe("the label editor", () => {
  it("asks the browser before the page closes with unsaved changes", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: template({ updated_at: "2026-06-27T09:00:00Z" }) }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("Changed");

    const dirtyUnload = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(dirtyUnload);
    expect(dirtyUnload.defaultPrevented).toBe(true);

    // A saved document holds its change, so the browser is not asked.
    await press(wrapper, "Save");
    expect(fetch).toHaveBeenCalledTimes(2);
    const savedUnload = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(savedUnload);
    expect(savedUnload.defaultPrevented).toBe(false);

    // Leaving the screen drops the listener.
    wrapper.unmount();
    const goneUnload = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(goneUnload);
    expect(goneUnload.defaultPrevented).toBe(false);
  });

  it("asks before opening another template discards unsaved changes", async () => {
    const second = template({
      id: "second",
      document: { ...renderSpec(), id: "second", name: "Second label" },
    });
    const fetch = fetches(answer({ body: template() }), answer({ body: second }));
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("Changed");

    await open(wrapper, "second");
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(wrapper.find(".editor__unsaved").text()).toContain(
      "Open the template second? The unsaved changes to the template on screen will be lost. There is no undo.",
    );

    // Keep editing closes the question, and the edit and the template stay.
    await button(wrapper, "Keep editing").trigger("click");
    expect(wrapper.find(".editor__unsaved").exists()).toBe(false);
    expect(wrapper.find("#object-content").element.value).toBe("Changed");
    expect(wrapper.find("h2").text()).toBe("Shipping label");
    expect(fetch).toHaveBeenCalledTimes(1);

    // Answering the question opens the other template and drops the edit.
    await open(wrapper, "second");
    await button(wrapper, "Open it and discard the changes").trigger("click");
    await flushPromises();
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(fetch.mock.calls[1][0]).toBe("/v1/templates/second");
    expect(wrapper.find("h2").text()).toBe("Second label");
    expect(wrapper.find(".editor__unsaved").exists()).toBe(false);
    expect(wrapper.text()).not.toContain("Unsaved changes.");
  });

  it("opens another template at once when no change is unsaved", async () => {
    const second = template({
      id: "second",
      document: { ...renderSpec(), id: "second", name: "Second label" },
    });
    const fetch = fetches(answer({ body: template() }), answer({ body: second }));
    const wrapper = await mounted();

    await open(wrapper);
    await open(wrapper, "second");

    expect(wrapper.find(".editor__unsaved").exists()).toBe(false);
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(wrapper.find("h2").text()).toBe("Second label");
  });

  it("asks before leaving the editor with unsaved changes", async () => {
    fetches(answer({ body: template() }));
    const { wrapper, router } = await mountedRoute();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("Changed");

    await router.push("/library");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/editor");
    expect(wrapper.find(".editor__unsaved").text()).toContain(
      "Leave this screen? The unsaved changes on screen will be lost. There is no undo.",
    );

    // Keep editing closes the question and stays on the screen.
    await button(wrapper, "Keep editing").trigger("click");
    expect(wrapper.find(".editor__unsaved").exists()).toBe(false);
    expect(router.currentRoute.value.path).toBe("/editor");

    // Answering the question leaves the screen.
    await router.push("/library");
    await flushPromises();
    await button(wrapper, "Leave and discard the changes").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/library");
  });

  it("leaves the editor without a question when the document is saved", async () => {
    fetches(
      answer({ body: template() }),
      answer({ body: template({ updated_at: "2026-06-27T09:00:00Z" }) }),
    );
    const { wrapper, router } = await mountedRoute();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("Changed");
    await press(wrapper, "Save");

    await router.push("/library");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/library");
    expect(wrapper.find(".editor__unsaved").exists()).toBe(false);
  });

  it("starts a blank template from the document the form names", async () => {
    const blank = template({
      id: "new_card",
      document: {
        renderspec: "1.0",
        id: "new_card",
        name: "New card",
        page: { width: 100, height: 60 },
        layers: [{ id: "layer_1", name: "Layer 1", objects: [] }],
      },
    });
    const fetch = fetches(answer({ status: 201, body: blank }));
    const wrapper = await mounted();

    await startBlank(wrapper, "new_card", "New card");

    expect(fetch).toHaveBeenCalledTimes(1);
    const [target, init] = fetch.mock.calls[0];
    expect(target).toBe("/v1/templates");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual(blank.document);

    expect(wrapper.find("h2").text()).toBe("New card");
    expect(wrapper.text()).toContain("page 100 × 60 mm");
    expect(wrapper.text()).toContain("1 layer");
    expect(wrapper.text()).toContain("This document holds no visible object.");
    expect(wrapper.text()).not.toContain("Unsaved changes.");
    expect(wrapper.find("input[name='template_id']").element.value).toBe("new_card");
    expect(wrapper.find("input[name='blank_id']").element.value).toBe("");
    expect(wrapper.find("input[name='blank_name']").element.value).toBe("");
  });

  it("refuses a blank template with an id that is not a slug, or with no name", async () => {
    const fetch = fetches();
    const wrapper = await mounted();

    await startBlank(wrapper, "new card", "New card");
    expect(wrapper.find(".editor__blank-note").text()).toBe(
      "RenderSpec requires an id of letters, numbers, underscores and hyphens (§4).",
    );

    await startBlank(wrapper, "new_card", "");
    expect(wrapper.find(".editor__blank-note").text()).toBe(
      "RenderSpec requires a name for the document (§4).",
    );
    expect(fetch).not.toHaveBeenCalled();
    expect(wrapper.find("h2").exists()).toBe(false);
  });

  it("asks before a blank template replaces unsaved changes", async () => {
    const blank = template({
      id: "new_card",
      document: {
        renderspec: "1.0",
        id: "new_card",
        name: "New card",
        page: { width: 100, height: 60 },
        layers: [{ id: "layer_1", name: "Layer 1", objects: [] }],
      },
    });
    const fetch = fetches(answer({ body: template() }), answer({ status: 201, body: blank }));
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("Changed");

    await startBlank(wrapper, "new_card", "New card");
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(wrapper.find(".editor__unsaved").text()).toContain(
      "Start a blank template? The unsaved changes to the template on screen will be lost. There is no undo.",
    );

    // Keep editing closes the question and keeps the edit on screen.
    await button(wrapper, "Keep editing").trigger("click");
    expect(wrapper.find(".editor__unsaved").exists()).toBe(false);
    expect(wrapper.find("h2").text()).toBe("Shipping label");
    expect(fetch).toHaveBeenCalledTimes(1);

    // Answering the question stores the blank template and drops the edit.
    await startBlank(wrapper, "new_card", "New card");
    await button(wrapper, "Start blank and discard the changes").trigger("click");
    await flushPromises();
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(fetch.mock.calls[1][0]).toBe("/v1/templates");
    expect(wrapper.find("h2").text()).toBe("New card");
  });

  it("shows the reason a blank template was refused and keeps the screen", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({
        status: 409,
        type: "application/problem+json",
        body: {
          type: "https://openlabelserver.org/errors/conflict",
          title: "Conflict",
          status: 409,
          detail: "A template with the id new_card already exists.",
        },
      }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await startBlank(wrapper, "new_card", "New card");

    expect(fetch).toHaveBeenCalledTimes(2);
    expect(wrapper.find(".editor__problem").text()).toContain(
      "A template with the id new_card already exists.",
    );
    expect(wrapper.find("h2").text()).toBe("Shipping label");
    expect(wrapper.find("input[name='blank_id']").element.value).toBe("new_card");
    expect(wrapper.find("input[name='blank_name']").element.value).toBe("New card");
  });

  it("opens a stored template and lists the layers and objects it holds", async () => {
    const fetch = fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);

    expect(fetch).toHaveBeenCalledTimes(1);
    const [target, init] = fetch.mock.calls[0];
    expect(target).toBe("/v1/templates/shipping-label");
    expect(init.method).toBe("GET");

    expect(wrapper.find("h1").text()).toBe("Label editor");
    expect(wrapper.find("h2").text()).toBe("Shipping label");
    expect(wrapper.text()).toContain("page 100 × 60 mm");
    expect(wrapper.text()).toContain("2 layers");

    const ids = wrapper.findAll(".editor__object").map((button) => button.text());
    expect(ids).toHaveLength(4);
    expect(ids[0]).toContain("frame");
    expect(ids[1]).toContain("title");
    expect(ids[1]).toContain("OpenLabel");
    expect(ids[2]).toContain("codes");
    expect(ids[3]).toContain("shipping.barcode");
  });

  it("sends the edited document to the validate operation", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "shipping.barcode");
    await wrapper.find("#object-content").setValue("XYZ-9");
    await press(wrapper, "Validate");

    expect(fetch).toHaveBeenCalledTimes(2);
    const [target, init] = fetch.mock.calls[1];
    expect(target).toBe("/v1/templates/shipping-label/validate");
    expect(init.method).toBe("POST");
    const sent = JSON.parse(init.body);
    expect(sent.layers[1].objects[1].objects[0].content).toBe("XYZ-9");
    expect(sent.layers[1].objects[1].objects[0].id).toBe("shipping.barcode");
    expect(wrapper.find("[role='status']").text()).toContain(
      "The server accepts this document.",
    );
  });

  it("offers only the properties the selected object's type publishes", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "frame");
    expect(wrapper.find("#object-width").exists()).toBe(true);
    expect(wrapper.find("#object-content").exists()).toBe(false);

    await selectObject(wrapper, "title");
    expect(wrapper.find("#object-content").exists()).toBe(true);
    expect(wrapper.find("#object-font_size").exists()).toBe(true);
    expect(wrapper.find("#object-symbology").exists()).toBe(false);
  });

  it("removes a property the editor cleared instead of sending an empty value", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await wrapper.find("#object-x").setValue("");
    await press(wrapper, "Validate");

    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].objects[0]).not.toHaveProperty("x");
    expect(sent.layers[1].objects[0].y).toBe(5);
  });

  it("says when changes are not saved yet", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    expect(wrapper.text()).not.toContain("Unsaved changes.");

    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("Edited");

    expect(wrapper.text()).toContain("Unsaved changes.");
  });

  it("keeps a property RenderSpec requires when its field is cleared", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("");
    await flushPromises();

    expect(wrapper.find("#object-content").element.value).toBe("OpenLabel");
    expect(wrapper.find(".editor__required").text()).toContain(
      "RenderSpec requires content",
    );
    expect(wrapper.text()).not.toContain("Unsaved changes.");

    await wrapper.find("#object-font_size").setValue("");
    expect(wrapper.find("#object-font_size").element.value).toBe("");

    await selectObject(wrapper, "frame");
    await wrapper.find("#object-width").setValue("");
    expect(wrapper.find("#object-width").element.value).toBe("100");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].objects[0].content).toBe("OpenLabel");
    expect(sent.layers[1].objects[0]).not.toHaveProperty("font_size");
    expect(sent.layers[0].objects[0].width).toBe(100);
  });

  it("refuses a number outside the schema's bounds and keeps the stored value", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");

    // §8.2.1: a text's font_size is above zero, so zero is refused and the field
    // shows the stored size again.
    await wrapper.find("#object-font_size").setValue("0");
    expect(wrapper.find("#object-font_size").element.value).toBe("12");
    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "RenderSpec requires the font size to be above 0, so the editor keeps its value.",
    );
    expect(wrapper.text()).not.toContain("Unsaved changes.");

    // §8.1: an object's opacity is from 0 to 1; the bounds themselves are valid.
    await wrapper.find("#object-opacity").setValue("0.5");
    expect(wrapper.find(".editor__edit-note").exists()).toBe(false);
    await wrapper.find("#object-opacity").setValue("1.5");
    expect(wrapper.find("#object-opacity").element.value).toBe("0.5");
    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "RenderSpec holds the opacity from 0 to 1, so the editor keeps its value.",
    );
    await wrapper.find("#object-opacity").setValue("0");
    expect(wrapper.find("#object-opacity").element.value).toBe("0");

    // §8.2.1: a text's line_spacing is 0.5 or more.
    await wrapper.find("#object-line_spacing").setValue("1.2");
    await wrapper.find("#object-line_spacing").setValue("0.4");
    expect(wrapper.find("#object-line_spacing").element.value).toBe("1.2");
    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "RenderSpec requires the line spacing to be 0.5 or more, so the editor keeps its value.",
    );

    // §8.2.2: a rect's width is zero or more, so zero is valid and a negative
    // value is refused.
    await selectObject(wrapper, "frame");
    await wrapper.find("#object-width").setValue("-5");
    expect(wrapper.find("#object-width").element.value).toBe("100");
    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "RenderSpec requires the width to be 0 or more, so the editor keeps its value.",
    );
    await wrapper.find("#object-width").setValue("0");
    expect(wrapper.find("#object-width").element.value).toBe("0");

    // The document the screen sends holds the values it kept and accepted, not
    // the ones it refused.
    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].objects[0]).toMatchObject({
      font_size: 12,
      opacity: 0,
      line_spacing: 1.2,
    });
    expect(sent.layers[0].objects[0].width).toBe(0);
  });

  it("bounds the radius, stroke width and caption numbers the schema bounds", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    await addObject(wrapper, "circle", "dot", { r: "5" });
    await wrapper.find("#object-r").setValue("0");
    expect(wrapper.find("#object-r").element.value).toBe("5");
    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "RenderSpec requires the radius to be above 0, so the editor keeps its value.",
    );
    await wrapper.find("#object-stroke_width").setValue("-1");
    expect(wrapper.find("#object-stroke_width").element.value).toBe("");
    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "RenderSpec requires the stroke width to be 0 or more, so the editor keeps its value.",
    );

    // §8.2.10: a barcode's caption gap is zero or more and its size is above zero.
    await selectObject(wrapper, "shipping.barcode");
    await wrapper.find("#object-caption_gap").setValue("-0.5");
    expect(wrapper.find("#object-caption_gap").element.value).toBe("");
    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "RenderSpec requires the caption gap to be 0 or more, so the editor keeps its value.",
    );
    await wrapper.find("#object-caption_font_size").setValue("0");
    expect(wrapper.find("#object-caption_font_size").element.value).toBe("");
    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "RenderSpec requires the caption font size to be above 0, so the editor keeps its value.",
    );

    // §8.2.5: a line's stroke width is above zero.
    await addObject(wrapper, "line", "rule", { x2: "20", y2: "0" });
    await wrapper.find("#object-stroke_width").setValue("0");
    expect(wrapper.find("#object-stroke_width").element.value).toBe("");
    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "RenderSpec requires the stroke width to be above 0, so the editor keeps its value.",
    );
  });

  it("marks the properties the selected type requires", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    const text = wrapper
      .findAll(".editor__properties label")
      .map((label) => label.text());
    expect(text.find((label) => label.startsWith("Content"))).toContain("(required)");
    expect(text.find((label) => label.startsWith("Font size"))).not.toContain(
      "(required)",
    );

    await selectObject(wrapper, "shipping.barcode");
    const barcode = wrapper
      .findAll(".editor__properties label")
      .map((label) => label.text());
    expect(barcode.find((label) => label.startsWith("Symbology"))).toContain(
      "(required)",
    );
  });

  it("offers no Default choice for a property its type requires", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "shipping.barcode");
    const symbologies = wrapper
      .find("#object-symbology")
      .findAll("option")
      .map((option) => option.text());
    expect(symbologies).not.toContain("Default");
    expect(symbologies).toContain("code128");

    await selectObject(wrapper, "title");
    const alignments = wrapper
      .find("#object-align")
      .findAll("option")
      .map((option) => option.text());
    expect(alignments).toContain("Default");
  });

  it("clears the validate and save messages when a property changes", async () => {
    fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
      answer({ body: { valid: true } }),
      answer({ body: { valid: true } }),
      answer({ body: template({ updated_at: "2026-06-27T09:00:00Z" }) }),
    );
    const wrapper = await mounted();
    const accepted = "The server accepts this document.";

    await open(wrapper);
    await selectObject(wrapper, "title");
    await press(wrapper, "Validate");
    expect(wrapper.text()).toContain(accepted);

    await wrapper.find("#object-content").setValue("Edited");
    expect(wrapper.text()).not.toContain(accepted);

    await press(wrapper, "Validate");
    expect(wrapper.text()).toContain(accepted);
    await wrapper.find("#object-wrap").setValue(true);
    expect(wrapper.text()).not.toContain(accepted);

    await press(wrapper, "Validate");
    expect(wrapper.text()).toContain(accepted);
    await wrapper.find("#object-align").setValue("center");
    expect(wrapper.text()).not.toContain(accepted);

    await press(wrapper, "Save");
    expect(wrapper.text()).toContain("Saved.");

    await selectObject(wrapper, "frame");
    await wrapper.find("#object-width").setValue("90");
    expect(wrapper.text()).not.toContain("Saved.");
  });

  it("clears a rejected answer when the property it names changes", async () => {
    fetches(
      answer({ body: template() }),
      answer({
        status: 422,
        type: "application/problem+json",
        body: {
          type: "https://openlabelserver.org/errors/validation-error",
          title: "Validation Error",
          status: 422,
          detail: "RenderSpec document failed schema validation.",
          errors: [
            {
              field: "layers[1].objects[0].font_size",
              code: "minimum",
              message: "must be greater than 0",
            },
          ],
        },
      }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await wrapper.find("#object-font_size").setValue("0");
    await press(wrapper, "Validate");
    expect(wrapper.find("[role='alert']").text()).toContain(
      "layers[1].objects[0].font_size",
    );

    await wrapper.find("#object-font_size").setValue("12");
    expect(wrapper.find("[role='alert']").exists()).toBe(false);
  });

  it("shows the field errors a rejected document carries", async () => {
    const detail = "RenderSpec document failed schema validation.";
    fetches(
      answer({ body: template() }),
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
              field: "layers[1].objects[0].font_size",
              code: "minimum",
              message: "must be greater than 0",
            },
          ],
        },
      }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await wrapper.find("#object-font_size").setValue("0");
    await press(wrapper, "Validate");

    const alert = wrapper.find("[role='alert']");
    expect(alert.text()).toContain(detail);
    expect(alert.text()).toContain("layers[1].objects[0].font_size");
    expect(alert.text()).toContain("must be greater than 0");
    expect(wrapper.text()).not.toContain("The server accepts this document.");
  });

  it("saves with the replace operation and shows the resource the server stored", async () => {
    const stored = renderSpec();
    stored.name = "Shipping label (edited)";
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: template({ document: stored, updated_at: "2026-06-27T09:00:00Z" }) }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("Edited");
    await press(wrapper, "Save");

    expect(fetch).toHaveBeenCalledTimes(2);
    const [target, init] = fetch.mock.calls[1];
    expect(target).toBe("/v1/templates/shipping-label");
    expect(init.method).toBe("PUT");
    expect(JSON.parse(init.body).layers[1].objects[0].content).toBe("Edited");

    expect(wrapper.find("h2").text()).toBe("Shipping label (edited)");
    const status = wrapper.findAll("[role='status']").map((node) => node.text());
    expect(status.join(" ")).toContain("Saved.");
    expect(status.join(" ")).toContain("2026-06-27T09:00:00Z");
    expect(wrapper.text()).not.toContain("Unsaved changes.");
  });

  it("shows the reason when the template cannot be read", async () => {
    const detail = "Template missing-label does not exist.";
    fetches(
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

    await open(wrapper, "missing-label");

    expect(wrapper.find("[role='alert']").text()).toContain(detail);
    expect(wrapper.findAll(".editor__object")).toHaveLength(0);
    expect(wrapper.find("h2").exists()).toBe(false);
  });

  it("creates a new template from the document on screen", async () => {
    const stored = renderSpec();
    stored.id = "shipping-label-copy";
    stored.name = "Shipping label copy";
    const fetch = fetches(
      answer({ body: template() }),
      answer({ status: 201, body: template({ id: stored.id, document: stored }) }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    expect(wrapper.find("input[name='new_name']").element.value).toBe(
      "Shipping label copy",
    );

    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("Edited");
    await createCopy(wrapper, "shipping-label-copy", "Shipping label copy");

    expect(fetch).toHaveBeenCalledTimes(2);
    const [target, init] = fetch.mock.calls[1];
    expect(target).toBe("/v1/templates");
    expect(init.method).toBe("POST");
    const sent = JSON.parse(init.body);
    expect(sent.id).toBe("shipping-label-copy");
    expect(sent.name).toBe("Shipping label copy");
    expect(sent.layers[1].objects[0].content).toBe("Edited");
    expect(sent).not.toHaveProperty("created_at");
    expect(sent).not.toHaveProperty("updated_at");

    expect(wrapper.find("h2").text()).toBe("Shipping label copy");
    expect(wrapper.find("input[name='template_id']").element.value).toBe(
      "shipping-label-copy",
    );
    const status = wrapper.findAll("[role='status']").map((node) => node.text());
    expect(status.join(" ")).toContain("Created.");
    expect(status.join(" ")).toContain("shipping-label-copy");
    expect(wrapper.text()).not.toContain("Unsaved changes.");
  });

  it("saves the template it created under its new id", async () => {
    const stored = renderSpec();
    stored.id = "shipping-label-copy";
    stored.name = "Shipping label copy";
    const fetch = fetches(
      answer({ body: template() }),
      answer({ status: 201, body: template({ id: stored.id, document: stored }) }),
      answer({ body: template({ id: stored.id, document: stored }) }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await createCopy(wrapper, "shipping-label-copy");
    await press(wrapper, "Save");

    const [target, init] = fetch.mock.calls[2];
    expect(target).toBe("/v1/templates/shipping-label-copy");
    expect(init.method).toBe("PUT");
    expect(JSON.parse(init.body).id).toBe("shipping-label-copy");
  });

  it("shows the reason when the new id is already taken", async () => {
    const detail = "Template shipping-label-copy already exists.";
    fetches(
      answer({ body: template() }),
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

    await open(wrapper);
    await createCopy(wrapper, "shipping-label-copy");

    expect(wrapper.find("[role='alert']").text()).toContain(detail);
    expect(wrapper.find("h2").text()).toBe("Shipping label");
    expect(wrapper.find("input[name='new_id']").element.value).toBe(
      "shipping-label-copy",
    );
  });

  it("drops the created message when a property changes", async () => {
    const stored = renderSpec();
    stored.id = "shipping-label-copy";
    stored.name = "Shipping label copy";
    fetches(
      answer({ body: template() }),
      answer({ status: 201, body: template({ id: stored.id, document: stored }) }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await createCopy(wrapper, "shipping-label-copy");
    expect(wrapper.text()).toContain("Created.");

    await selectObject(wrapper, "frame");
    await wrapper.find("#object-width").setValue("90");

    expect(wrapper.text()).not.toContain("Created.");
    expect(wrapper.text()).toContain("Unsaved changes.");
  });

  async function addObject(wrapper, type, id, values = {}, parent) {
    if (parent) {
      await wrapper.find("select[name='add_parent']").setValue(parent);
    }
    await wrapper.find("select[name='add_type']").setValue(type);
    await wrapper.find("input[name='add_object_id']").setValue(id);
    for (const [name, value] of Object.entries(values)) {
      const input = wrapper.find(`[name='add_${name}']`);
      await input.setValue(value);
    }
    await wrapper.find(".editor__add").trigger("submit");
    await flushPromises();
  }

  it("adds an object with the properties its type requires", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await addObject(wrapper, "rect", "box", {
      width: "20",
      height: "10",
      x: "12",
      y: "8",
    });

    const ids = wrapper.findAll(".editor__object").map((button) => button.text());
    expect(ids).toHaveLength(5);
    expect(ids[4]).toContain("box");
    expect(ids[4]).toContain("rect");
    expect(wrapper.find("#object-width").element.value).toBe("20");
    expect(wrapper.text()).toContain("Unsaved changes.");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].objects[2]).toEqual({
      id: "box",
      type: "rect",
      x: 12,
      y: 8,
      width: 20,
      height: 10,
    });
  });

  it("adds the object to the layer the form names", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await addObject(wrapper, "text", "note", { content: "Hello" }, "layers[0]");
    await press(wrapper, "Validate");

    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[0].objects[1]).toEqual({
      id: "note",
      type: "text",
      x: 0,
      y: 0,
      content: "Hello",
    });
    expect(sent.layers[1].objects).toHaveLength(2);
  });

  function addTypes(wrapper) {
    return wrapper
      .find("select[name='add_type']")
      .findAll("option")
      .map((option) => option.element.value);
  }

  it("offers the object types whose required properties the form can fill", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    const types = addTypes(wrapper);
    expect(types).toContain("text");
    expect(types).toContain("barcode");
    expect(types).toContain("polyline");
    expect(types).toContain("polygon");
    // A group's required `objects` starts empty, and a later object joins it.
    expect(types).toContain("group");
    // The fixture registers no asset, so an image has no asset to name.
    expect(types).not.toContain("image");
  });

  function addParents(wrapper) {
    return wrapper
      .find("select[name='add_parent']")
      .findAll("option")
      .map((option) => option.element.value);
  }

  it("adds a group, then an object that joins it", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    // The layer, then the groups it holds (§8.2.12), so a child can name one.
    expect(addParents(wrapper)).toEqual([
      "layers[0]",
      "layers[1]",
      "layers[1].objects[1]",
    ]);

    await addObject(wrapper, "group", "card");
    expect(wrapper.find(".editor__subject").text()).toContain("card");
    expect(addParents(wrapper)).toContain("layers[1].objects[2]");
    // A group draws nothing itself, so the canvas has no shape for it.
    expect(figure(wrapper, "layers[1].objects[2]")).toBeUndefined();

    await addObject(
      wrapper,
      "rect",
      "stamp",
      { width: "20", height: "10", x: "4", y: "6" },
      "layers[1].objects[2]",
    );
    expect(wrapper.find(".editor__object--selected").text()).toContain("stamp");
    const shape = figure(wrapper, "layers[1].objects[2].objects[0]");
    // The child draws in the group's space, with its own place as its transform.
    expect(shape.attributes("transform")).toBe("translate(4 6)");
    expect(shape.find("rect").attributes("width")).toBe("20");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].objects[2]).toEqual({
      id: "card",
      type: "group",
      x: 0,
      y: 0,
      objects: [
        { id: "stamp", type: "rect", x: 4, y: 6, width: 20, height: 10 },
      ],
    });
    expect(sent.layers[1].objects).toHaveLength(3);
  });

  it("offers a group its parent group holds, at any depth", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await addObject(wrapper, "group", "card");
    await addObject(wrapper, "group", "inner", {}, "layers[1].objects[2]");
    const names = wrapper
      .find("select[name='add_parent']")
      .findAll("option")
      .map((option) => option.element.textContent.trim());
    expect(names).toContain("Content / card");
    expect(names).toContain("Content / card / inner");

    await addObject(
      wrapper,
      "rect",
      "stamp",
      { width: "4", height: "4" },
      "layers[1].objects[2].objects[0]",
    );
    expect(figure(wrapper, "layers[1].objects[2].objects[0].objects[0]")).toBeDefined();

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].objects[2].objects[0].objects).toEqual([
      { id: "stamp", type: "rect", x: 0, y: 0, width: 4, height: 4 },
    ]);
  });

  it("refuses an id another group's child holds", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    await addObject(wrapper, "group", "card");
    // §11 rule 6 keeps an object's id unique in its layer, groups included.
    await addObject(
      wrapper,
      "rect",
      "codes",
      { width: "5", height: "5" },
      "layers[1].objects[2]",
    );

    expect(wrapper.find(".editor__add-note").text()).toContain(
      "This layer already holds an object with the id codes.",
    );
    expect(wrapper.findAll(".editor__object")).toHaveLength(5);
  });

  it("offers an image when the document registers an asset", async () => {
    fetches(answer({ body: template({ document: withAssets(LOGO, MARK) }) }));
    const wrapper = await mounted();

    await open(wrapper);
    expect(addTypes(wrapper)).toContain("image");

    await wrapper.find("select[name='add_type']").setValue("image");
    const assets = wrapper
      .find("select[name='add_asset_id']")
      .findAll("option")
      .map((option) => option.element.value);
    expect(assets).toEqual(["logo", "mark"]);
    expect(wrapper.find("#add-asset_id").element.value).toBe("logo");
    expect(wrapper.find("#add-width").exists()).toBe(true);
    expect(wrapper.find("#add-height").exists()).toBe(true);
    expect(wrapper.find("#add-preserve_aspect_ratio").exists()).toBe(false);
  });

  it("adds an image from an asset the document registers", async () => {
    const fetch = fetches(
      answer({ body: template({ document: withAssets(LOGO, MARK) }) }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await addObject(wrapper, "image", "logo-img", {
      asset_id: "mark",
      width: "30",
      height: "20",
    });

    expect(wrapper.find(".editor__subject").text()).toContain("logo-img");
    // The canvas draws the viewport the document asks for, not the asset pixels.
    const drawn = figure(wrapper, "layers[1].objects[2]").find("rect");
    expect(drawn.attributes("width")).toBe("30");
    expect(drawn.attributes("height")).toBe("20");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].objects[2]).toEqual({
      id: "logo-img",
      type: "image",
      x: 0,
      y: 0,
      asset_id: "mark",
      width: 30,
      height: 20,
    });
    // The registry the document carries stays as it was.
    expect(sent.assets).toEqual([LOGO, MARK]);
  });

  it("adds an asset to the registry and then offers an image", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    expect(addTypes(wrapper)).not.toContain("image");
    expect(wrapper.text()).toContain("This document registers no asset");

    await addAssetEntry(wrapper, "logo", "svg", "assets/logo.svg");

    const row = assetRow(wrapper, "logo");
    expect(row.text()).toContain("svg");
    expect(row.text()).toContain("assets/logo.svg");
    expect(wrapper.text()).toContain("Unsaved changes.");
    // An image can now name the asset the registry holds.
    expect(addTypes(wrapper)).toContain("image");
    await wrapper.find("select[name='add_type']").setValue("image");
    expect(wrapper.find("#add-asset_id").element.value).toBe("logo");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.assets).toEqual([LOGO]);
  });

  it("removes an asset from the registry, and drops the empty list", async () => {
    const fetch = fetches(
      answer({ body: template({ document: withAssets(LOGO, MARK) }) }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await assetRow(wrapper, "mark").find("button").trigger("click");
    await flushPromises();

    expect(assetRow(wrapper, "mark")).toBeUndefined();
    expect(assetRow(wrapper, "logo")).toBeDefined();
    expect(wrapper.find(".editor__asset-note").text()).toContain(
      "Removed the asset mark",
    );

    await assetRow(wrapper, "logo").find("button").trigger("click");
    await flushPromises();

    expect(wrapper.findAll(".editor__asset")).toHaveLength(0);
    expect(addTypes(wrapper)).not.toContain("image");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect("assets" in sent).toBe(false);
  });

  it("refuses an asset with no id, no source, or an id the registry holds", async () => {
    const fetch = fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    await addAssetEntry(wrapper, "", "svg", "assets/logo.svg");
    expect(wrapper.find(".editor__asset-note").text()).toContain(
      "RenderSpec requires an id for every asset",
    );

    await addAssetEntry(wrapper, "logo", "svg", "");
    expect(wrapper.find(".editor__asset-note").text()).toContain(
      "RenderSpec requires a source for every asset",
    );

    await addAssetEntry(wrapper, "logo", "svg", "assets/logo.svg");
    await addAssetEntry(wrapper, "logo", "png", "assets/other.png");
    expect(wrapper.find(".editor__asset-note").text()).toContain(
      "The document already holds an asset with the id logo.",
    );
    expect(wrapper.findAll(".editor__asset")).toHaveLength(1);
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("keeps an asset an image object names", async () => {
    const fetch = fetches(answer({ body: template({ document: withImage("logo") }) }));
    const wrapper = await mounted();

    await open(wrapper);
    await assetRow(wrapper, "logo").find("button").trigger("click");
    await flushPromises();

    // §11 rule 2 keeps every image's asset in the registry.
    expect(assetRow(wrapper, "logo")).toBeDefined();
    expect(wrapper.find(".editor__asset-note").text()).toContain("logo-img");
    expect(wrapper.text()).not.toContain("Unsaved changes.");
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("uploads a file through the asset API and registers the stored asset", async () => {
    const stored = {
      id: "ast_mark0001",
      object: "asset",
      name: "mark.png",
      content_type: "image/png",
      size_bytes: 4,
      sha256: "a".repeat(64),
      url: "http://testserver/v1/assets/ast_mark0001/content",
      created_at: "2026-06-26T10:00:00Z",
    };
    const fetch = fetches(
      answer({ body: template() }),
      answer({ status: 201, body: stored }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();
    const file = new File(["png"], "mark.png", { type: "image/png" });

    await open(wrapper);
    await uploadAsset(wrapper, "mark", file);

    const [target, init] = fetch.mock.calls[1];
    expect(target).toBe("/v1/assets");
    expect(init.method).toBe("POST");
    expect(init.body).toBeInstanceOf(FormData);
    expect(init.body.get("file")).toBe(file);
    expect(init.headers["content-type"]).toBeUndefined();

    const row = assetRow(wrapper, "mark");
    expect(row.text()).toContain("png");
    expect(row.text()).toContain(stored.url);
    expect(wrapper.find(".editor__asset-note").text()).toContain(
      "Uploaded mark.png as ast_mark0001",
    );
    expect(wrapper.text()).toContain("Unsaved changes.");
    expect(wrapper.find("input[name='asset_upload_id']").element.value).toBe("");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[2][1].body);
    expect(sent.assets).toEqual([{ id: "mark", type: "png", source: stored.url }]);
  });

  it("refuses an upload with no file or with an id the registry holds", async () => {
    const fetch = fetches(answer({ body: template({ document: withAssets(LOGO) }) }));
    const wrapper = await mounted();
    const file = new File(["png"], "mark.png", { type: "image/png" });

    await open(wrapper);
    await uploadAsset(wrapper, "mark", null);
    expect(wrapper.find(".editor__asset-note").text()).toContain(
      "Choose a file to upload.",
    );

    await uploadAsset(wrapper, "logo", file);
    expect(wrapper.find(".editor__asset-note").text()).toContain(
      "The document already holds an asset with the id logo.",
    );
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(wrapper.findAll(".editor__asset")).toHaveLength(1);
  });

  it("keeps the registry unchanged when the upload is not an image type", async () => {
    const stored = {
      id: "ast_font0001",
      object: "asset",
      name: "Inter.ttf",
      content_type: "font/ttf",
      size_bytes: 4,
      sha256: "b".repeat(64),
      url: "http://testserver/v1/assets/ast_font0001/content",
    };
    const fetch = fetches(
      answer({ body: template() }),
      answer({ status: 201, body: stored }),
    );
    const wrapper = await mounted();
    const file = new File(["ttf"], "Inter.ttf", { type: "font/ttf" });

    await open(wrapper);
    await uploadAsset(wrapper, "inter", file);

    expect(fetch).toHaveBeenCalledTimes(2);
    expect(wrapper.findAll(".editor__asset")).toHaveLength(0);
    expect(wrapper.find(".editor__asset-note").text()).toContain("font/ttf");
    expect(wrapper.text()).not.toContain("Unsaved changes.");
  });

  it("shows the reason the server refused an upload", async () => {
    const detail = 'The content type "image/webp" is not one API §8.6 allows.';
    const fetch = fetches(
      answer({ body: template() }),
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
              field: "content_type",
              message: "must be one of: image/png, image/jpeg, image/svg+xml",
            },
          ],
        },
      }),
    );
    const wrapper = await mounted();
    const file = new File(["webp"], "mark.webp", { type: "image/webp" });

    await open(wrapper);
    await uploadAsset(wrapper, "mark", file);

    expect(fetch).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).toContain(detail);
    expect(wrapper.text()).toContain("content_type");
    expect(wrapper.text()).toContain("must be one of");
    expect(wrapper.findAll(".editor__asset")).toHaveLength(0);
    expect(wrapper.text()).not.toContain("Unsaved changes.");
    expect(wrapper.find(".editor__asset-upload button").text()).toBe("Upload and add");
  });

  it("adds a font variant to the registry and starts a new family", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    expect(wrapper.text()).toContain("This document registers no font.");

    await addFontEntry(wrapper, "Roboto", "normal", "normal", "fonts/Roboto-Regular.ttf");
    const row = fontRow(wrapper, "Roboto");
    expect(row.text()).toContain("normal");
    expect(row.text()).toContain("fonts/Roboto-Regular.ttf");
    expect(wrapper.find(".editor__font-note").text()).toContain(
      "Added the normal normal variant of Roboto",
    );
    expect(wrapper.text()).toContain("Unsaved changes.");

    // A variant with another weight joins the family the registry now names.
    await addFontEntry(wrapper, "Roboto", "normal", "bold", "fonts/Roboto-Bold.ttf");
    expect(fontRow(wrapper, "Roboto").findAll(".editor__font-variant")).toHaveLength(2);
    expect(wrapper.findAll(".editor__font")).toHaveLength(1);

    // A new family starts a second registry entry.
    await addFontEntry(wrapper, "Inter", "italic", "400", "fonts/Inter-Italic.ttf");
    expect(wrapper.findAll(".editor__font")).toHaveLength(2);
    expect(wrapper.find("input[name='font_registry_family']").element.value).toBe("");
    expect(wrapper.find("input[name='font_registry_source']").element.value).toBe("");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.fonts).toEqual([
      {
        family: "Roboto",
        variants: [
          { style: "normal", weight: "normal", source: "fonts/Roboto-Regular.ttf" },
          { style: "normal", weight: "bold", source: "fonts/Roboto-Bold.ttf" },
        ],
      },
      {
        family: "Inter",
        variants: [{ style: "italic", weight: "400", source: "fonts/Inter-Italic.ttf" }],
      },
    ]);
  });

  it("refuses a font variant with no family, no source, or one the family holds", async () => {
    const fetch = fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    await addFontEntry(wrapper, "", "normal", "normal", "fonts/Roboto-Regular.ttf");
    expect(wrapper.find(".editor__font-note").text()).toContain(
      "RenderSpec requires a family for every font",
    );

    await addFontEntry(wrapper, "Roboto", "normal", "normal", "");
    expect(wrapper.find(".editor__font-note").text()).toContain(
      "RenderSpec requires a source for every font variant",
    );

    await addFontEntry(wrapper, "Roboto", "", "normal", "fonts/Roboto-Regular.ttf");
    expect(wrapper.find(".editor__font-note").text()).toContain(
      "RenderSpec holds a font variant's style as normal, italic or oblique",
    );

    await addFontEntry(wrapper, "Roboto", "normal", "", "fonts/Roboto-Regular.ttf");
    expect(wrapper.find(".editor__font-note").text()).toContain(
      "RenderSpec holds a font variant's weight as normal, bold or a number from 100 to 900",
    );

    await addFontEntry(wrapper, "Roboto", "normal", "normal", "fonts/Roboto-Regular.ttf");
    await addFontEntry(wrapper, "Roboto", "normal", "normal", "fonts/Roboto-Copy.ttf");
    expect(wrapper.find(".editor__font-note").text()).toContain(
      "The font family Roboto already holds a variant with style normal and weight normal.",
    );
    expect(fontRow(wrapper, "Roboto").findAll(".editor__font-variant")).toHaveLength(1);
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("removes a font variant, and drops the family and the empty list", async () => {
    const document = {
      ...renderSpec(),
      fonts: [
        {
          family: "Roboto",
          variants: [
            { style: "normal", weight: "normal", source: "fonts/Roboto-Regular.ttf" },
            { style: "normal", weight: "bold", source: "fonts/Roboto-Bold.ttf" },
          ],
        },
        {
          family: "Inter",
          variants: [{ style: "italic", weight: "400", source: "fonts/Inter-Italic.ttf" }],
        },
      ],
    };
    const fetch = fetches(
      answer({ body: template({ document }) }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    expect(fontRow(wrapper, "Roboto").findAll(".editor__font-variant")).toHaveLength(2);

    await dropFontVariant(wrapper, "Roboto", 1);
    expect(fontRow(wrapper, "Roboto").findAll(".editor__font-variant")).toHaveLength(1);
    expect(wrapper.find(".editor__font-note").text()).toContain(
      "Removed the normal bold variant of Roboto",
    );

    await dropFontVariant(wrapper, "Roboto", 0);
    expect(fontRow(wrapper, "Roboto")).toBeUndefined();
    expect(fontRow(wrapper, "Inter")).toBeDefined();

    await dropFontVariant(wrapper, "Inter", 0);
    expect(wrapper.findAll(".editor__font")).toHaveLength(0);
    expect(wrapper.text()).toContain("This document registers no font.");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect("fonts" in sent).toBe(false);
  });

  it("adds a polyline and a polygon from the points the form names", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await addObject(wrapper, "polyline", "zig", { points: "0,0 10,0 10,5" });
    expect(wrapper.find(".editor__subject").text()).toContain("zig");
    expect(figure(wrapper, "layers[1].objects[2]").find("polyline").attributes("points")).toBe(
      "0,0 10,0 10,5",
    );

    await addObject(wrapper, "polygon", "sign", { points: "0,0 5,0 0,5" });
    expect(figure(wrapper, "layers[1].objects[3]").find("polygon").attributes("points")).toBe(
      "0,0 5,0 0,5",
    );
    // The panel shows the list the Add form filled as the x,y pairs it stores.
    expect(wrapper.find("#object-points").element.value).toBe("0,0 5,0 0,5");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].objects[2]).toEqual({
      id: "zig",
      type: "polyline",
      x: 0,
      y: 0,
      points: [
        [0, 0],
        [10, 0],
        [10, 5],
      ],
    });
    expect(sent.layers[1].objects[3]).toEqual({
      id: "sign",
      type: "polygon",
      x: 0,
      y: 0,
      points: [
        [0, 0],
        [5, 0],
        [0, 5],
      ],
    });
  });

  it("refuses points that are not a pair, or too few of them", async () => {
    const fetch = fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    await addObject(wrapper, "polyline", "zig", { points: "0,0 10" });
    expect(wrapper.find(".editor__add-note").text()).toContain(
      "Points must be x,y number pairs separated by spaces",
    );

    // The schema names three points for a polygon (§8.2.7), so two are not enough.
    await addObject(wrapper, "polygon", "sign", { points: "0,0 5,5" });
    expect(wrapper.find(".editor__add-note").text()).toContain(
      "RenderSpec requires 3 points for a polygon object.",
    );

    expect(wrapper.findAll(".editor__object")).toHaveLength(4);
    expect(wrapper.text()).not.toContain("Unsaved changes.");
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("edits the points of a polygon, and refuses text the schema would reject", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await addObject(wrapper, "polygon", "sign", { points: "0,0 5,0 0,5" });
    expect(wrapper.find("#object-points").element.value).toBe("0,0 5,0 0,5");

    // The schema names three points for a polygon (§8.2.7), so two are refused.
    // The field keeps the text the writer typed, so the list can be typed in, and
    // the stored list stays in the document.
    await wrapper.find("#object-points").setValue("0,0 5,5");
    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "RenderSpec requires 3 points for a polygon object. The object keeps its stored points.",
    );
    expect(wrapper.find("#object-points").element.value).toBe("0,0 5,5");

    // Text that is not a number pair is refused the same way.
    await wrapper.find("#object-points").setValue("0,0 ten");
    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "Points must be x,y number pairs separated by spaces",
    );
    expect(wrapper.find("#object-points").element.value).toBe("0,0 ten");

    // An emptied field is refused as a required property, and shows the stored
    // points as the text the panel gives them, not as a joined array.
    await wrapper.find("#object-points").setValue("");
    expect(wrapper.find(".editor__required").text()).toContain(
      "RenderSpec requires points for a polygon object",
    );
    expect(wrapper.find("#object-points").element.value).toBe("0,0 5,0 0,5");

    await wrapper.find("#object-points").setValue("0,0 10,0 10,10 0,10");
    expect(wrapper.find(".editor__edit-note").exists()).toBe(false);
    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].objects[2].points).toEqual([
      [0, 0],
      [10, 0],
      [10, 10],
      [0, 10],
    ]);
  });

  it("asks for the properties a type requires and refuses an empty one", async () => {
    const fetch = fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    await wrapper.find("select[name='add_type']").setValue("barcode");
    expect(wrapper.find("#add-symbology").element.value).toBe("code128");
    expect(wrapper.find("#add-width").exists()).toBe(true);
    expect(wrapper.find("#add-color").exists()).toBe(false);

    await addObject(wrapper, "barcode", "code", { content: "ABC-1", width: "40" });

    expect(wrapper.find(".editor__add-note").text()).toContain(
      "RenderSpec requires height",
    );
    expect(wrapper.findAll(".editor__object")).toHaveLength(4);
    expect(wrapper.text()).not.toContain("Unsaved changes.");
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("refuses an id the layer holds and a size of zero", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    await addObject(wrapper, "qrcode", "title", { content: "X", size: "20" });
    expect(wrapper.find(".editor__add-note").text()).toContain(
      "already holds an object with the id title",
    );

    await addObject(wrapper, "qrcode", "code", { content: "X", size: "0" });
    expect(wrapper.find(".editor__add-note").text()).toContain(
      "requires size greater than 0",
    );
    expect(wrapper.findAll(".editor__object")).toHaveLength(4);
  });

  it("deletes the selected object from the layer that holds it", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await press(wrapper, "Delete this object");

    const ids = wrapper.findAll(".editor__object").map((button) => button.text());
    expect(ids).toHaveLength(3);
    expect(ids.join(" ")).not.toContain("title");
    expect(wrapper.find(".editor__edit-note").text()).toContain("Removed title");
    expect(wrapper.text()).toContain(
      "Select an object or a layer to change its properties.",
    );
    expect(wrapper.text()).toContain("Unsaved changes.");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].objects).toHaveLength(1);
    expect(sent.layers[1].objects[0].id).toBe("codes");
  });

  it("deletes a group's child and keeps the group", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "shipping.barcode");
    await press(wrapper, "Delete this object");

    const ids = wrapper.findAll(".editor__object").map((button) => button.text());
    expect(ids.join(" ")).not.toContain("shipping.barcode");
    expect(ids.join(" ")).toContain("codes");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].objects[1].id).toBe("codes");
    expect(sent.layers[1].objects[1].objects).toEqual([]);
  });

  it("keeps the layer when its last object goes", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "frame");
    await press(wrapper, "Delete this object");

    expect(wrapper.text()).toContain("0 objects");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[0].objects).toEqual([]);
    expect(sent.layers).toHaveLength(2);
  });

  it("brings the selected object forward in its layer", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await press(wrapper, "Bring forward one place");

    const ids = wrapper.findAll(".editor__object").map((entry) => entry.text());
    expect(ids[1]).toContain("codes");
    expect(ids[2]).toContain("shipping.barcode");
    expect(ids[3]).toContain("title");
    expect(wrapper.find(".editor__subject").text()).toContain("title");
    expect(wrapper.find(".editor__subject").text()).toContain("layers[1].objects[1]");
    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "Moved title one place forward in the layer",
    );
    expect(wrapper.text()).toContain("Unsaved changes.");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].objects.map((object) => object.id)).toEqual(["codes", "title"]);
    expect(sent.layers[1].objects[1].content).toBe("OpenLabel");
  });

  it("sends the selected object back in its layer", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "codes");
    await press(wrapper, "Send back one place");

    const ids = wrapper.findAll(".editor__object").map((entry) => entry.text());
    expect(ids[1]).toContain("codes");
    expect(ids[2]).toContain("shipping.barcode");
    expect(ids[3]).toContain("title");
    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "Moved codes one place back in the layer",
    );

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].objects.map((object) => object.id)).toEqual(["codes", "title"]);
    expect(sent.layers[1].objects[0].objects).toHaveLength(1);
  });

  it("moves a group's child among its siblings only", async () => {
    const document = renderSpec();
    document.layers[1].objects[1].objects.push({
      id: "note",
      type: "text",
      x: 5,
      y: 50,
      content: "Handle with care",
    });
    const fetch = fetches(
      answer({ body: template({ document }) }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "shipping.barcode");
    await press(wrapper, "Bring forward one place");

    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "Moved shipping.barcode one place forward in its group",
    );
    expect(wrapper.find(".editor__subject").text()).toContain(
      "layers[1].objects[1].objects[1]",
    );

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].objects.map((object) => object.id)).toEqual(["title", "codes"]);
    expect(sent.layers[1].objects[1].objects.map((object) => object.id)).toEqual([
      "note",
      "shipping.barcode",
    ]);
  });

  it("stops at the ends of the order it draws", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);

    await selectObject(wrapper, "frame");
    expect(button(wrapper, "Send back one place").attributes("disabled")).toBeDefined();
    expect(button(wrapper, "Bring forward one place").attributes("disabled")).toBeDefined();

    await selectObject(wrapper, "title");
    expect(button(wrapper, "Send back one place").attributes("disabled")).toBeDefined();
    expect(button(wrapper, "Bring forward one place").attributes("disabled")).toBeUndefined();

    await selectObject(wrapper, "codes");
    expect(button(wrapper, "Send back one place").attributes("disabled")).toBeUndefined();
    expect(button(wrapper, "Bring forward one place").attributes("disabled")).toBeDefined();
  });

  it("moves the selected object into a group at any depth", async () => {
    const document = renderSpec();
    document.layers[1].objects[1].objects.push({
      id: "inner",
      type: "group",
      x: 0,
      y: 0,
      objects: [{ id: "note", type: "text", x: 5, y: 50, content: "Handle with care" }],
    });
    const fetch = fetches(
      answer({ body: template({ document }) }),
      answer({ body: { valid: true } }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await press(wrapper, "Validate");
    expect(wrapper.text()).toContain("The server accepts this document.");

    await moveInto(wrapper, "layers[1].objects[1].objects[1]");

    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "Moved title into the group Content / codes / inner",
    );
    // The group moved up by one place when title left the layer above it.
    expect(wrapper.find(".editor__subject").text()).toContain(
      "layers[1].objects[0].objects[1].objects[1]",
    );
    expect(wrapper.text()).not.toContain("The server accepts this document.");
    expect(wrapper.text()).toContain("Unsaved changes.");
    expect(wrapper.find("select[name='move_parent']").element.value).toBe("");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[2][1].body);
    expect(sent.layers[1].objects.map((object) => object.id)).toEqual(["codes"]);
    expect(sent.layers[1].objects[0].objects.map((object) => object.id)).toEqual([
      "shipping.barcode",
      "inner",
    ]);
    expect(sent.layers[1].objects[0].objects[1].objects.map((object) => object.id)).toEqual([
      "note",
      "title",
    ]);
    expect(sent.layers[1].objects[0].objects[1].objects[1].content).toBe("OpenLabel");
  });

  it("moves a group's child back out to its layer", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "shipping.barcode");
    await moveInto(wrapper, "layers[1]");

    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "Moved shipping.barcode out to the layer Content",
    );
    expect(wrapper.find(".editor__subject").text()).toContain("layers[1].objects[2]");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].objects.map((object) => object.id)).toEqual([
      "title",
      "codes",
      "shipping.barcode",
    ]);
    expect(sent.layers[1].objects[1].objects).toEqual([]);
  });

  it("offers every place in the document, apart from the one that holds the object", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);

    // The object sits in a group of Content, so that group would move nothing, and
    // both layers are places it can join.
    await selectObject(wrapper, "shipping.barcode");
    expect(placeOptions(wrapper)).toEqual(["", "layers[0]", "layers[1]"]);
    expect(wrapper.find("select[name='move_parent']").text()).toContain("Background");
    expect(wrapper.find("select[name='move_parent']").text()).toContain("Content");

    // An object directly in a layer can join another layer, or a group it holds.
    await selectObject(wrapper, "frame");
    expect(placeOptions(wrapper)).toEqual(["", "layers[1]", "layers[1].objects[1]"]);

    // A group sits in a layer, so it can move to another layer but not into
    // itself, and the layer that holds it would move nothing.
    await selectObject(wrapper, "codes");
    expect(placeOptions(wrapper)).toEqual(["", "layers[0]"]);
  });

  it("moves an object into another layer", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await moveInto(wrapper, "layers[0]");

    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "Moved title into the layer Background",
    );
    expect(wrapper.find(".editor__subject").text()).toContain("layers[0].objects[1]");
    expect(wrapper.text()).toContain("Unsaved changes.");

    // The object joins the end of that layer's array, so it draws over the objects
    // already there, and the layer draws over the one below it (§6 rule 2).
    expect(
      wrapper.findAll(".editor__figure").map((shape) => shape.attributes("data-path")),
    ).toEqual([
      "layers[0].objects[0]",
      "layers[0].objects[1]",
      "layers[1].objects[0].objects[0]",
    ]);

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[0].objects.map((object) => object.id)).toEqual(["frame", "title"]);
    expect(sent.layers[1].objects.map((object) => object.id)).toEqual(["codes"]);
  });

  it("moves an object into a group of another layer", async () => {
    const document = renderSpec();
    document.layers[0].objects.push({
      id: "frame_group",
      type: "group",
      x: 0,
      y: 0,
      objects: [],
    });
    const fetch = fetches(
      answer({ body: template({ document }) }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await moveInto(wrapper, "layers[0].objects[1]");

    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "Moved title into the group Background / frame_group",
    );
    expect(wrapper.find(".editor__subject").text()).toContain(
      "layers[0].objects[1].objects[0]",
    );

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[0].objects[1].objects.map((object) => object.id)).toEqual(["title"]);
    expect(sent.layers[1].objects.map((object) => object.id)).toEqual(["codes"]);
  });

  it("leaves out a layer that already holds the object's id", async () => {
    const document = renderSpec();
    // §11 rule 6 keeps an id unique in its layer, so Background can hold this id
    // just as Content's barcode does.
    document.layers[0].objects.push({
      id: "shipping.barcode",
      type: "text",
      x: 2,
      y: 2,
      content: "Taken",
    });
    fetches(answer({ body: template({ document }) }));
    const wrapper = await mounted();

    await open(wrapper);
    // The barcode shows the content it states, so the two objects that share the
    // id are told apart by it.
    const barcode = wrapper
      .findAll(".editor__object")
      .find(
        (button) =>
          button.find("strong").text() === "shipping.barcode" &&
          button.text().includes("ABC-123"),
      );
    await barcode.trigger("click");
    await flushPromises();

    expect(placeOptions(wrapper)).toEqual(["", "layers[1]"]);
    expect(wrapper.find("select[name='move_parent']").text()).not.toContain("Background");
    expect(wrapper.find(".editor__move-hint").text()).toContain(
      "already holds an object with this id",
    );
  });

  it("drops the server's answer when an object is deleted", async () => {
    fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    expect(wrapper.find(".editor__delete").exists()).toBe(false);

    await selectObject(wrapper, "title");
    await press(wrapper, "Validate");
    expect(wrapper.text()).toContain("The server accepts this document.");

    await press(wrapper, "Delete this object");

    expect(wrapper.text()).not.toContain("The server accepts this document.");
    expect(wrapper.find(".editor__edit-note").text()).toContain("Removed title");
  });

  it("draws the page and every object in the order the renderer draws them", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);

    expect(wrapper.find(".editor__page").attributes("viewBox")).toBe("0 0 100 60");
    const paths = wrapper
      .findAll(".editor__figure")
      .map((shape) => shape.attributes("data-path"));
    expect(paths).toEqual([
      "layers[0].objects[0]",
      "layers[1].objects[0]",
      "layers[1].objects[1].objects[0]",
    ]);

    const frame = figure(wrapper, "layers[0].objects[0]");
    expect(frame.find("rect").attributes()).toMatchObject({
      x: "0",
      y: "0",
      width: "100",
      height: "60",
      fill: "#ffffff",
    });
    expect(frame.find("title").text()).toBe("frame (rect)");

    const title = figure(wrapper, "layers[1].objects[0]");
    expect(title.find("text").text()).toBe("OpenLabel");
    expect(Number(title.find("text").attributes("font-size"))).toBeCloseTo(4.2333, 3);

    const barcode = figure(wrapper, "layers[1].objects[1].objects[0]");
    expect(barcode.attributes("transform")).toBe("translate(5 30)");
    expect(barcode.find("rect").attributes()).toMatchObject({
      width: "40",
      height: "15",
      fill: "#ffffff",
    });
    // The canvas draws no bars or modules, so it marks the symbol area as a guide
    // instead of drawing a border the renderer does not draw.
    expect(barcode.find("rect").attributes("stroke")).toBeUndefined();
    expect(barcode.classes()).toContain("editor__figure--empty");
  });

  it("draws each object type in its own millimetres", async () => {
    const document = renderSpec();
    document.layers = [
      {
        id: "shapes",
        name: "Shapes",
        objects: [
          { id: "ring", type: "circle", x: 50, y: 30, r: 4, stroke_color: "#000000" },
          { id: "oval", type: "ellipse", x: 60, y: 30, rx: 4, ry: 2, fill_color: "#123456" },
          { id: "rule", type: "line", x: 10, y: 40, x2: 30, y2: 45 },
          { id: "zig", type: "polyline", points: [[0, 0], [5, 5]] },
          { id: "sign", type: "polygon", points: [[0, 0], [5, 0], [0, 5]], fill_color: "#654321" },
          { id: "glyph", type: "path", d: "M 0 0 L 4 4", stroke_color: "#000000" },
          { id: "note", type: "text", x: 5, y: 50, content: "Hello", font_size: 10, width: 20, align: "center", font_weight: "bold" },
          { id: "photo", type: "image", asset_id: "logo", x: 100, y: 10, width: 20, height: 10 },
          { id: "qr", type: "qrcode", x: 150, y: 60, content: "ABC", size: 12 },
        ],
      },
    ];
    fetches(answer({ body: template({ document }) }));
    const wrapper = await mounted();

    await open(wrapper);

    expect(figure(wrapper, "layers[0].objects[0]").find("circle").attributes()).toMatchObject({
      cx: "0",
      cy: "0",
      r: "4",
    });
    expect(figure(wrapper, "layers[0].objects[0]").attributes("transform")).toBe(
      "translate(50 30)",
    );
    expect(figure(wrapper, "layers[0].objects[1]").find("ellipse").attributes()).toMatchObject({
      rx: "4",
      ry: "2",
      fill: "#123456",
    });
    expect(figure(wrapper, "layers[0].objects[2]").find("line").attributes()).toMatchObject({
      x1: "0",
      y1: "0",
      x2: "30",
      y2: "45",
    });
    expect(figure(wrapper, "layers[0].objects[3]").find("polyline").attributes("points")).toBe(
      "0,0 5,5",
    );
    expect(figure(wrapper, "layers[0].objects[4]").find("polygon").attributes("points")).toBe(
      "0,0 5,0 0,5",
    );
    expect(figure(wrapper, "layers[0].objects[5]").find("path").attributes("d")).toBe(
      "M 0 0 L 4 4",
    );

    const note = figure(wrapper, "layers[0].objects[6]");
    expect(note.find("text").text()).toBe("Hello");
    expect(note.find("text").attributes()).toMatchObject({
      x: "10",
      "text-anchor": "middle",
      "font-weight": "bold",
      "font-style": "normal",
      "font-family": "Helvetica",
    });

    const photo = figure(wrapper, "layers[0].objects[7]");
    expect(photo.classes()).toContain("editor__figure--empty");
    expect(photo.find("rect").attributes()).toMatchObject({ width: "20", height: "10" });

    expect(figure(wrapper, "layers[0].objects[8]").find("rect").attributes()).toMatchObject({
      width: "12",
      height: "12",
    });
  });

  it("keeps the rotation, scale, opacity and visibility the document sets", async () => {
    const document = renderSpec();
    document.layers[0].visible = false;
    document.layers[1].opacity = 0.5;
    document.layers[1].objects = [
      {
        id: "badge",
        type: "rect",
        x: 5,
        y: 10,
        width: 20,
        height: 8,
        rotation: 90,
        scale_x: 2,
        scale_y: 2,
        opacity: 0.5,
        fill_color: "#ffffff",
      },
      { id: "hidden", type: "rect", x: 0, y: 0, width: 5, height: 5, visible: false },
    ];
    fetches(answer({ body: template({ document }) }));
    const wrapper = await mounted();

    await open(wrapper);

    const paths = wrapper
      .findAll(".editor__figure")
      .map((shape) => shape.attributes("data-path"));
    expect(paths).toEqual(["layers[1].objects[0]"]);

    const badge = figure(wrapper, "layers[1].objects[0]");
    expect(badge.attributes("transform")).toBe("translate(5 10) rotate(90) scale(2 2)");
    expect(badge.attributes("opacity")).toBe("0.25");
  });

  it("applies the transforms a document states, in the order §9.1 reads them", async () => {
    const document = renderSpec();
    document.layers[1].objects = [
      {
        id: "moved",
        type: "rect",
        x: 5,
        y: 10,
        width: 20,
        height: 8,
        fill_color: "#ffffff",
        transforms: [
          { type: "translate", x: 2, y: 3 },
          { type: "scale", sx: 2, sy: 0.5 },
          { type: "rotate", angle: 30, cx: 1, cy: 2 },
          { type: "matrix", matrix: [1, 0, 0, 1, 4, 5] },
        ],
      },
      {
        id: "turned",
        type: "circle",
        x: 40,
        y: 20,
        r: 4,
        stroke_color: "#000000",
        transforms: [{ type: "rotate", angle: 90 }],
      },
    ];
    fetches(answer({ body: template({ document }) }));
    const wrapper = await mounted();

    await open(wrapper);

    // Each entry follows the object's own scale, as §9's product names it, and a
    // rotation about a point moves that point to the origin first.
    expect(figure(wrapper, "layers[1].objects[0]").attributes("transform")).toBe(
      "translate(5 10) translate(2 3) scale(2 0.5) translate(1 2) rotate(30) " +
        "translate(-1 -2) matrix(1 0 0 1 4 5)",
    );
    // A rotation with no centre turns about the object's own origin.
    expect(figure(wrapper, "layers[1].objects[1]").attributes("transform")).toBe(
      "translate(40 20) rotate(90)",
    );
  });

  it("resizes an object in its own millimetres when it states a transform", async () => {
    const document = renderSpec();
    document.layers = [
      {
        id: "shapes",
        name: "Shapes",
        objects: [
          {
            id: "card",
            type: "rect",
            x: 0,
            y: 0,
            width: 20,
            height: 10,
            fill_color: "#ffffff",
            transforms: [{ type: "scale", sx: 2, sy: 1 }],
          },
        ],
      },
    ];
    const fetch = fetches(
      answer({ body: template({ document }) }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    // 160 pixels across are 20 mm on the page, and the object's own scale of 2
    // makes that 10 mm of its `width`; its `height` does not change.
    await resizeFigure(wrapper, "layers[0].objects[0]", [400, 250], [560, 250]);

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[0].objects[0]).toMatchObject({ width: 30, height: 10 });
  });

  it("selects the object a shape on the canvas names", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);

    await figure(wrapper, "layers[1].objects[1].objects[0]").trigger("click");
    expect(wrapper.find(".editor__subject").text()).toContain("shipping.barcode");
    expect(wrapper.find(".editor__subject").text()).toContain(
      "layers[1].objects[1].objects[0]",
    );
    expect(figure(wrapper, "layers[1].objects[1].objects[0]").classes()).toContain(
      "editor__figure--selected",
    );

    await figure(wrapper, "layers[0].objects[0]").trigger("click");
    expect(wrapper.find(".editor__subject").text()).toContain("frame");
  });

  it("shows one label of a document with stock", async () => {
    const document = renderSpec();
    document.stock = {
      width: 40,
      height: 20,
      rows: 3,
      columns: 2,
      margin_left: 5,
      margin_top: 5,
      horizontal_pitch: 45,
      vertical_pitch: 25,
    };
    fetches(answer({ body: template({ document }) }));
    const wrapper = await mounted();

    await open(wrapper);

    expect(wrapper.find(".editor__page").attributes("viewBox")).toBe("0 0 40 20");
    expect(wrapper.find(".editor__canvas-note").text()).toContain(
      "The canvas shows one label of the stock.",
    );
  });

  it("moves an object by the distance a drag travels", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    // The page is 100 × 60 mm on an 800 × 500 pixel element: 0.125 mm a pixel
    // across and 0.12 mm a pixel down.
    await dragFigure(wrapper, "layers[0].objects[0]", [100, 100], [200, 150]);

    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "Moved frame to x 12.5, y 6 mm.",
    );
    expect(wrapper.text()).toContain("Unsaved changes.");
    expect(figure(wrapper, "layers[0].objects[0]").attributes("transform")).toBe(
      "translate(12.5 6)",
    );

    // A browser sends a click when the drag ends; it must not wipe the note.
    await figure(wrapper, "layers[0].objects[0]").trigger("click");
    expect(wrapper.find(".editor__edit-note").text()).toContain("Moved frame");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[0].objects[0]).toMatchObject({ x: 12.5, y: 6 });
  });

  it("moves a group's child along the group's own axes", async () => {
    const document = renderSpec();
    document.layers = [
      {
        id: "content",
        name: "Content",
        objects: [
          {
            id: "pivot",
            type: "group",
            x: 10,
            y: 10,
            rotation: 90,
            objects: [
              { id: "card", type: "rect", x: 1, y: 2, width: 30, height: 10, fill_color: "#ffffff" },
            ],
          },
        ],
      },
    ];
    const fetch = fetches(
      answer({ body: template({ document }) }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    // The group turns 90°, so a finger that travels 10 mm right moves the card
    // 10 mm down in the group's own space.
    await dragFigure(wrapper, "layers[0].objects[0].objects[0]", [100, 100], [180, 100]);

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[0].objects[0].objects[0]).toMatchObject({ x: 1, y: -8 });
  });

  it("keeps the document as it is when a press does not move", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    stubPageSize(wrapper);
    const shape = figure(wrapper, "layers[1].objects[0]");
    await shape.trigger("pointerdown", { clientX: 100, clientY: 100, pointerId: 1 });
    await shape.trigger("pointerup", { clientX: 100, clientY: 100, pointerId: 1 });
    await flushPromises();

    expect(wrapper.find(".editor__edit-note").exists()).toBe(false);
    expect(wrapper.text()).not.toContain("Unsaved changes.");
    expect(wrapper.find(".editor__subject").text()).toContain("title");
  });

  it("resizes an object by the distance its handle travels", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    // The page is 100 × 60 mm on an 800 × 500 pixel element: 0.125 mm a pixel
    // across and 0.12 mm a pixel down.
    await resizeFigure(wrapper, "layers[0].objects[0]", [100, 100], [200, 150]);

    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "Resized frame to width 112.5, height 66 mm.",
    );
    expect(wrapper.text()).toContain("Unsaved changes.");
    expect(figure(wrapper, "layers[0].objects[0]").find("rect").attributes()).toMatchObject({
      width: "112.5",
      height: "66",
    });

    // A browser sends a click when the resize ends; it must not wipe the note.
    await figure(wrapper, "layers[0].objects[0]").trigger("click");
    expect(wrapper.find(".editor__edit-note").text()).toContain("Resized frame");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[0].objects[0]).toMatchObject({ width: 112.5, height: 66 });
  });

  it("resizes a circle and a qrcode by their one size", async () => {
    const document = renderSpec();
    document.layers = [
      {
        id: "shapes",
        name: "Shapes",
        objects: [
          { id: "ring", type: "circle", x: 50, y: 30, r: 4, stroke_color: "#000000" },
          { id: "qr", type: "qrcode", x: 20, y: 10, content: "ABC", size: 12 },
        ],
      },
    ];
    const fetch = fetches(
      answer({ body: template({ document }) }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    // 80 pixels across and 40 down are 10 mm and 4.8 mm; their mean is 7.4.
    await resizeFigure(wrapper, "layers[0].objects[0]", [100, 100], [180, 140]);
    expect(wrapper.find(".editor__edit-note").text()).toContain("Resized ring to r 11.4 mm.");

    // 60 pixels across is 7.5 mm, and with no drop its mean is 3.75 mm.
    await resizeFigure(wrapper, "layers[0].objects[1]", [100, 100], [160, 100]);
    expect(wrapper.find(".editor__edit-note").text()).toContain("Resized qr to size 15.75 mm.");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[0].objects[0]).toMatchObject({ r: 11.4 });
    expect(sent.layers[0].objects[1]).toMatchObject({ size: 15.75 });
  });

  it("resizes a group's child along the group's own axes", async () => {
    const document = renderSpec();
    document.layers = [
      {
        id: "content",
        name: "Content",
        objects: [
          {
            id: "pivot",
            type: "group",
            x: 10,
            y: 10,
            rotation: 90,
            objects: [
              { id: "card", type: "rect", x: 1, y: 2, width: 30, height: 10, fill_color: "#ffffff" },
            ],
          },
        ],
      },
    ];
    const fetch = fetches(
      answer({ body: template({ document }) }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    // The group turns 90°, so a pointer that travels 9.6 mm down grows the card
    // 9.6 mm across in the group's own space and leaves its height as it was.
    await resizeFigure(wrapper, "layers[0].objects[0].objects[0]", [100, 100], [100, 180]);

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[0].objects[0].objects[0]).toMatchObject({ width: 39.6, height: 10 });
  });

  it("turns a group's child about its own anchor, wherever the group sits", async () => {
    const document = renderSpec();
    document.layers = [
      {
        id: "content",
        name: "Content",
        objects: [
          {
            id: "pivot",
            type: "group",
            x: 10,
            y: 10,
            objects: [
              { id: "card", type: "rect", x: 0, y: 0, width: 20, height: 10, fill_color: "#ffffff" },
            ],
          },
        ],
      },
    ];
    const fetch = fetches(
      answer({ body: template({ document }) }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    // The card's anchor is the group's own origin, at (10, 10) mm. A pointer that
    // starts 10 mm across and 2.5 mm down from it and ends 2.5 mm across and 10 mm
    // down turns the card 61.93° about that point, not about the page origin.
    await handleFigure(
      wrapper,
      "layers[0].objects[0].objects[0]",
      ".editor__turn",
      [160, 104.1667],
      [100, 166.6667],
    );

    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "Turned card to 61.93 degrees.",
    );

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[0].objects[0].objects[0]).toMatchObject({ rotation: 61.93 });
  });

  it("scales a group's child about its own anchor, wherever the group sits", async () => {
    const document = renderSpec();
    document.layers = [
      {
        id: "content",
        name: "Content",
        objects: [
          {
            id: "pivot",
            type: "group",
            x: 10,
            y: 10,
            objects: [
              { id: "card", type: "rect", x: 0, y: 0, width: 20, height: 10, fill_color: "#ffffff" },
            ],
          },
        ],
      },
    ];
    const fetch = fetches(
      answer({ body: template({ document }) }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    // The scale handle sits at (17, 7) mm in the card's own space, which is (27, 17)
    // mm on the page. The pointer leaves for twice that distance from the anchor.
    await handleFigure(
      wrapper,
      "layers[0].objects[0].objects[0]",
      ".editor__scale",
      [216, 141.6667],
      [352, 200],
    );

    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "Scaled card to scale_x 2, scale_y 2.",
    );

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[0].objects[0].objects[0]).toMatchObject({
      scale_x: 2,
      scale_y: 2,
    });
  });

  it("stops a resize at the smallest size the schema accepts", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    // 900 pixels across and 800 down are more than the frame's own 100 × 60 mm.
    await resizeFigure(wrapper, "layers[0].objects[0]", [1000, 900], [100, 100]);

    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "Resized frame to width 0.1, height 0.1 mm.",
    );
    expect(figure(wrapper, "layers[0].objects[0]").find("rect").attributes()).toMatchObject({
      width: "0.1",
      height: "0.1",
    });
  });

  it("offers a handle only where the object has a box", async () => {
    const document = renderSpec();
    document.layers = [
      {
        id: "shapes",
        name: "Shapes",
        objects: [
          { id: "frame", type: "rect", x: 0, y: 0, width: 20, height: 10, fill_color: "#ffffff" },
          { id: "rule", type: "line", x: 10, y: 40, x2: 30, y2: 45 },
          { id: "note", type: "text", x: 5, y: 5, content: "OpenLabel", font_size: 12 },
        ],
      },
    ];
    fetches(answer({ body: template({ document }) }));
    const wrapper = await mounted();

    await open(wrapper);
    // A rect states its size, so its box has a corner and an edge for a handle.
    await figure(wrapper, "layers[0].objects[0]").trigger("click");
    expect(wrapper.findAll(".editor__resize")).toHaveLength(1);
    expect(wrapper.findAll(".editor__scale")).toHaveLength(1);
    expect(wrapper.findAll(".editor__turn")).toHaveLength(1);
    expect(wrapper.find(".editor__selection").attributes()).toMatchObject({
      width: "20",
      height: "10",
    });

    // A line runs between two points and a text without a width is measured by the
    // renderer, so the canvas has no box to sit a handle on for either.
    await figure(wrapper, "layers[0].objects[1]").trigger("click");
    expect(wrapper.findAll(".editor__resize")).toHaveLength(0);
    expect(wrapper.findAll(".editor__scale")).toHaveLength(0);
    expect(wrapper.findAll(".editor__turn")).toHaveLength(0);
    await figure(wrapper, "layers[0].objects[2]").trigger("click");
    expect(wrapper.findAll(".editor__resize")).toHaveLength(0);
    expect(wrapper.findAll(".editor__turn")).toHaveLength(0);
  });

  it("turns an object by the angle its handle travels", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    // The frame fills the page from 0,0, so the round handle sits at the middle of
    // its top edge. The pointer leaves that point for (288, 300) pixels, which is
    // (36, 36) mm from the anchor: 45° clockwise (§9).
    await handleFigure(wrapper, "layers[0].objects[0]", ".editor__turn", [400, 0], [288, 300]);

    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "Turned frame to 45 degrees.",
    );
    expect(wrapper.text()).toContain("Unsaved changes.");
    expect(figure(wrapper, "layers[0].objects[0]").attributes("transform")).toBe(
      "rotate(45)",
    );

    // A browser sends a click when the turn ends; it must not wipe the note.
    await figure(wrapper, "layers[0].objects[0]").trigger("click");
    expect(wrapper.find(".editor__edit-note").text()).toContain("Turned frame");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[0].objects[0]).toMatchObject({ rotation: 45 });
  });

  it("scales an object by the ratio its handle travels", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    // The pointer starts at (50, 30) mm from the frame's anchor and leaves for
    // (75, 36) mm: one and a half times as far across, and one and a fifth as far
    // down.
    await handleFigure(wrapper, "layers[0].objects[0]", ".editor__scale", [400, 250], [600, 300]);

    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "Scaled frame to scale_x 1.5, scale_y 1.2.",
    );
    expect(figure(wrapper, "layers[0].objects[0]").attributes("transform")).toBe(
      "scale(1.5 1.2)",
    );

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[0].objects[0]).toMatchObject({ scale_x: 1.5, scale_y: 1.2 });
  });

  it("stops a scale at the smallest factor", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    // The pointer ends on the frame's own anchor, so each distance is zero and the
    // ratio would be none at all.
    await handleFigure(wrapper, "layers[0].objects[0]", ".editor__scale", [400, 250], [0, 0]);

    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "Scaled frame to scale_x 0.01, scale_y 0.01.",
    );
  });

  it("drops the server's answer when a drag moves an object", async () => {
    fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await press(wrapper, "Validate");
    expect(wrapper.text()).toContain("The server accepts this document.");

    await dragFigure(wrapper, "layers[1].objects[0]", [100, 100], [140, 100]);

    expect(wrapper.text()).not.toContain("The server accepts this document.");
    expect(wrapper.find(".editor__edit-note").text()).toContain("Moved title to x 10,");
  });

  it("uses ID patterns the browser accepts and refuses an id outside them", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);

    const patterns = wrapper
      .findAll("input[pattern]")
      .map((input) => input.attributes("pattern"));
    expect(patterns).toHaveLength(4);
    for (const pattern of patterns) {
      // HTML compiles `pattern` with the `v` flag; an invalid pattern is ignored
      // and a console error is logged instead of refusing the field.
      const check = new RegExp(`^(?:${pattern})$`, "v");
      expect(check.test("shipping-label")).toBe(true);
      expect(check.test("shipping label!")).toBe(false);
    }
  });
});

describe("the label editor's transforms", () => {
  it("adds a transform to the selected object, after the ones it holds", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await addTransform(wrapper, "translate", { x: "2", y: "3" });
    await addTransform(wrapper, "scale", { sx: "2", sy: "0.5" });

    // §9.1 composes the list in the order it holds, so each new entry joins the end.
    const lines = wrapper.findAll(".editor__transform").map((line) => line.text());
    expect(lines).toEqual(["translate by 2, 3 mm", "scale by 2 × 0.5"]);
    expect(wrapper.text()).toContain("Unsaved changes.");
    expect(figure(wrapper, "layers[1].objects[0]").attributes("transform")).toBe(
      "translate(5 5) translate(2 3) scale(2 0.5)",
    );

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].objects[0].transforms).toEqual([
      { type: "translate", x: 2, y: 3 },
      { type: "scale", sx: 2, sy: 0.5 },
    ]);
  });

  it("reads a rotate about a named centre and the six numbers of a matrix", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "frame");
    await addTransform(wrapper, "rotate", { angle: "30", cx: "1", cy: "2" });
    // A matrix starts at the identity, which changes nothing, so only the two
    // numbers that move the object are typed.
    await addTransform(wrapper, "matrix", { e: "4", f: "5" });

    const lines = wrapper.findAll(".editor__transform").map((line) => line.text());
    expect(lines).toEqual(["rotate 30° about 1, 2 mm", "matrix 1 0 0 1 4 5"]);
    expect(figure(wrapper, "layers[0].objects[0]").attributes("transform")).toBe(
      "translate(1 2) rotate(30) translate(-1 -2) matrix(1 0 0 1 4 5)",
    );
  });

  it("refuses a transform whose required number is missing", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "frame");
    await addTransform(wrapper, "translate", { x: "2" });

    expect(wrapper.find(".editor__transform-note").text()).toContain(
      "RenderSpec requires y for a translate transform",
    );
    expect(wrapper.findAll(".editor__transform")).toHaveLength(0);
    expect(wrapper.text()).not.toContain("Unsaved changes.");

    await addTransform(wrapper, "matrix", { b: "" });
    expect(wrapper.find(".editor__transform-note").text()).toContain(
      "RenderSpec requires b for a matrix transform",
    );
    expect(wrapper.findAll(".editor__transform")).toHaveLength(0);
  });

  it("removes one entry, and the list when its last entry goes", async () => {
    const document = renderSpec();
    document.layers[1].objects[0].transforms = [
      { type: "translate", x: 2, y: 3 },
      { type: "scale", sx: 2, sy: 0.5 },
    ];
    const fetch = fetches(
      answer({ body: template({ document }) }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    expect(wrapper.findAll(".editor__transform")).toHaveLength(2);

    await wrapper.findAll(".editor__transform-list button")[0].trigger("click");
    await flushPromises();
    expect(wrapper.findAll(".editor__transform").map((line) => line.text())).toEqual([
      "scale by 2 × 0.5",
    ]);
    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "Removed translate by 2, 3 mm",
    );

    await wrapper.findAll(".editor__transform-list button")[0].trigger("click");
    await flushPromises();
    expect(wrapper.findAll(".editor__transform")).toHaveLength(0);
    expect(wrapper.text()).toContain("This object states no transform.");
    expect(figure(wrapper, "layers[1].objects[0]").attributes("transform")).toBe(
      "translate(5 5)",
    );

    // An object that states no entry holds no list, so the property goes with the
    // last entry rather than staying as an empty array.
    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].objects[0]).not.toHaveProperty("transforms");
  });
});

describe("the label editor's layers", () => {
  it("adds a layer at the top of the drawing order and selects it", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await press(wrapper, "Add a layer");

    expect(wrapper.findAll(".editor__layer")).toHaveLength(3);
    expect(wrapper.find(".editor__subject").text()).toContain("Layer 1 (layer)");
    expect(wrapper.find(".editor__layer-note").text()).toContain(
      "Added the layer Layer 1 at the top of the drawing order.",
    );
    expect(wrapper.text()).toContain("Unsaved changes.");

    // §6 rule 2 draws the last layer over every other one, so the new layer joins
    // the end of the array, and the Add form fills it with an empty list.
    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers.map((layer) => layer.id)).toEqual([
      "background",
      "content",
      "layer_1",
    ]);
    expect(sent.layers[2].objects).toEqual([]);
  });

  it("renames a layer, and refuses an id the document holds", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectLayer(wrapper, "Content");

    await wrapper.find("input[name='layer_name']").setValue("Codes");
    expect(wrapper.find(".editor__layer-note").text()).toContain(
      "Renamed the layer Content to Codes.",
    );

    // §11 rule 6 keeps a layer's id unique in the document, not only in its place.
    await wrapper.find("input[name='layer_id']").setValue("background");
    expect(wrapper.find("input[name='layer_id']").element.value).toBe("content");
    expect(wrapper.find(".editor__layer-note").text()).toContain(
      "The document already holds a layer with the id background.",
    );

    await wrapper.find("input[name='layer_id']").setValue("codes_layer");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].name).toBe("Codes");
    expect(sent.layers[1].id).toBe("codes_layer");
  });

  it("hides a layer and sets its opacity", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    expect(wrapper.findAll(".editor__figure")).toHaveLength(3);

    await selectLayer(wrapper, "Content");
    await wrapper.find("input[name='layer_visible']").setValue(false);
    await flushPromises();

    // §6 rule 3 draws none of a hidden layer's objects, so the canvas drops them.
    expect(
      wrapper.findAll(".editor__figure").map((shape) => shape.attributes("data-path")),
    ).toEqual(["layers[0].objects[0]"]);
    expect(wrapper.findAll(".editor__layer-state").map((state) => state.text())).toEqual([
      "Hidden",
    ]);

    await wrapper.find("input[name='layer_visible']").setValue(true);
    await flushPromises();
    await wrapper.find("input[name='layer_opacity']").setValue("0.5");
    await flushPromises();

    // The canvas applies the layer's opacity to every object in it, a group's
    // child included.
    expect(figure(wrapper, "layers[1].objects[0]").attributes("opacity")).toBe("0.5");
    expect(
      figure(wrapper, "layers[1].objects[1].objects[0]").attributes("opacity"),
    ).toBe("0.5");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    // A shown layer states nothing, because RenderSpec draws a layer as visible by
    // default.
    expect(sent.layers[1]).not.toHaveProperty("visible");
    expect(sent.layers[1].opacity).toBe(0.5);
  });

  it("keeps a layer's values the schema would reject", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    await selectLayer(wrapper, "Content");

    await wrapper.find("input[name='layer_opacity']").setValue("1.5");
    expect(wrapper.find("input[name='layer_opacity']").element.value).toBe("1");
    expect(wrapper.find(".editor__layer-note").text()).toContain(
      "RenderSpec holds a layer's opacity from 0 to 1",
    );
    expect(wrapper.text()).not.toContain("Unsaved changes.");

    await wrapper.find("input[name='layer_name']").setValue("");
    expect(wrapper.find("input[name='layer_name']").element.value).toBe("Content");
    expect(wrapper.find(".editor__layer-note").text()).toContain(
      "RenderSpec requires a name for every layer",
    );
    expect(wrapper.text()).not.toContain("Unsaved changes.");
  });

  it("moves a layer in the drawing order and stops at the two ends", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectLayer(wrapper, "Content");
    expect(
      button(wrapper, "Send this layer back one place").attributes("disabled"),
    ).toBeUndefined();
    expect(
      button(wrapper, "Bring this layer forward one place").attributes("disabled"),
    ).toBeDefined();

    await press(wrapper, "Send this layer back one place");

    expect(
      button(wrapper, "Send this layer back one place").attributes("disabled"),
    ).toBeDefined();
    // The canvas draws the layers in the order the array now holds them.
    expect(
      wrapper.findAll(".editor__figure").map((shape) => shape.attributes("data-path")),
    ).toEqual([
      "layers[0].objects[0]",
      "layers[0].objects[1].objects[0]",
      "layers[1].objects[0]",
    ]);

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers.map((layer) => layer.id)).toEqual(["content", "background"]);
  });

  it("deletes a layer with its objects, and keeps the last one", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectLayer(wrapper, "Content");
    await press(wrapper, "Delete this layer");

    expect(wrapper.findAll(".editor__layer")).toHaveLength(1);
    expect(wrapper.findAll(".editor__object")).toHaveLength(1);
    expect(wrapper.find(".editor__layer-note").text()).toContain(
      "Removed the layer Content and the 3 objects it held.",
    );

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers.map((layer) => layer.id)).toEqual(["background"]);

    await selectLayer(wrapper, "Background");
    await press(wrapper, "Delete this layer");

    // The schema requires at least one layer, so the last one stays.
    expect(wrapper.findAll(".editor__layer")).toHaveLength(1);
    expect(wrapper.find(".editor__layer-note").text()).toContain(
      "RenderSpec requires at least one layer",
    );
  });
});

describe("the label editor's page and stock", () => {
  it("changes the page size, and the canvas draws the page it now states", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    expect(wrapper.find(".editor__page").attributes("viewBox")).toBe("0 0 100 60");

    await wrapper.find("input[name='page_width']").setValue("120");
    await flushPromises();

    // §5.1 sizes the page, and the canvas draws that plane.
    expect(wrapper.find(".editor__page").attributes("viewBox")).toBe("0 0 120 60");
    expect(wrapper.text()).toContain("page 120 × 60 mm");
    expect(wrapper.find(".editor__sheet-note").text()).toContain(
      "Set the page width to 120 mm.",
    );
    expect(wrapper.text()).toContain("Unsaved changes.");

    await wrapper.find("input[name='page_height']").setValue("80");
    await flushPromises();

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.page).toEqual({ width: 120, height: 80 });
  });

  it("keeps a page size the schema would reject", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);

    // §5.1 requires both numbers and requires each to be greater than zero.
    await wrapper.find("input[name='page_width']").setValue("0");
    expect(wrapper.find("input[name='page_width']").element.value).toBe("100");
    expect(wrapper.find(".editor__sheet-note").text()).toContain(
      "The page width must be above 0.",
    );
    expect(wrapper.text()).not.toContain("Unsaved changes.");

    await wrapper.find("input[name='page_height']").setValue("");
    expect(wrapper.find("input[name='page_height']").element.value).toBe("60");
    expect(wrapper.find(".editor__sheet-note").text()).toContain(
      "The page height must be a number.",
    );
  });

  it("adds a stock of one label per sheet and sends it", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    expect(wrapper.findAll("input[name^='stock_']")).toHaveLength(0);

    await press(wrapper, "Add a stock of one label per sheet");

    // §5.2 requires all eight properties, so the form states them from the page.
    expect(wrapper.findAll("input[name^='stock_']")).toHaveLength(8);
    expect(wrapper.find("input[name='stock_width']").element.value).toBe("100");
    expect(wrapper.find("input[name='stock_height']").element.value).toBe("60");
    expect(wrapper.find("input[name='stock_rows']").element.value).toBe("1");
    expect(wrapper.find("input[name='stock_margin_top']").element.value).toBe("0");
    expect(wrapper.find(".editor__sheet-note").text()).toContain(
      "Added a stock of one label per sheet, 100 × 60 mm.",
    );
    // The canvas draws one label of the stock, not the whole page.
    expect(wrapper.find(".editor__canvas-note").text()).toContain(
      "The canvas shows one label of the stock.",
    );

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.stock).toEqual({
      width: 100,
      height: 60,
      rows: 1,
      columns: 1,
      margin_left: 0,
      margin_top: 0,
      horizontal_pitch: 100,
      vertical_pitch: 60,
    });
  });

  it("changes the stock and keeps the values the schema would reject", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await press(wrapper, "Add a stock of one label per sheet");

    await wrapper.find("input[name='stock_width']").setValue("30");
    await wrapper.find("input[name='stock_columns']").setValue("3");
    await wrapper.find("input[name='stock_horizontal_pitch']").setValue("33");
    await flushPromises();

    // The canvas draws the label the stock now sizes.
    expect(wrapper.find(".editor__page").attributes("viewBox")).toBe("0 0 30 60");
    expect(wrapper.find(".editor__sheet-note").text()).toContain(
      "Set the horizontal pitch to 33 mm.",
    );

    // §5.2 bounds every property: a whole row, a margin of zero or more, a size
    // above zero.
    await wrapper.find("input[name='stock_rows']").setValue("0");
    expect(wrapper.find("input[name='stock_rows']").element.value).toBe("1");
    expect(wrapper.find(".editor__sheet-note").text()).toContain(
      "The row count must be a whole number of one or more.",
    );

    await wrapper.find("input[name='stock_margin_left']").setValue("-2");
    expect(wrapper.find("input[name='stock_margin_left']").element.value).toBe("0");
    expect(wrapper.find(".editor__sheet-note").text()).toContain(
      "The left margin must be 0 or more.",
    );

    await wrapper.find("input[name='stock_width']").setValue("");
    expect(wrapper.find("input[name='stock_width']").element.value).toBe("30");
    expect(wrapper.find(".editor__sheet-note").text()).toContain(
      "The label width must be a number.",
    );

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.stock.width).toBe(30);
    expect(sent.stock.columns).toBe(3);
    expect(sent.stock.rows).toBe(1);
    expect(sent.stock.horizontal_pitch).toBe(33);
    expect(sent.stock.margin_left).toBe(0);
  });

  it("removes the stock, so the objects sit on the page itself", async () => {
    const fetch = fetches(
      answer({ body: template({ document: withStock(SHEET) }) }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    expect(wrapper.find(".editor__page").attributes("viewBox")).toBe("0 0 45 20");

    await press(wrapper, "Remove the stock");

    expect(wrapper.findAll("input[name^='stock_']")).toHaveLength(0);
    expect(wrapper.find(".editor__canvas-note").exists()).toBe(false);
    expect(wrapper.find(".editor__page").attributes("viewBox")).toBe("0 0 100 60");
    expect(wrapper.find(".editor__sheet-note").text()).toContain(
      "Removed the stock of 45 × 20 mm labels",
    );

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent).not.toHaveProperty("stock");
    expect(sent.page).toEqual({ width: 100, height: 60 });
  });
});

describe("the label editor's sheet view", () => {
  /** The fixture in stock-grid mode on a page that holds every label of SHEET. */
  function sheetDocument() {
    const document = renderSpec();
    document.page = { width: 101, height: 76 };
    document.stock = { ...SHEET };
    return document;
  }

  it("draws every label of a stock on the page, at its margins and pitch", async () => {
    fetches(answer({ body: template({ document: sheetDocument() }) }));
    const wrapper = await mounted();

    await open(wrapper);
    // The one-label view stays the default, as the page-absolute canvas is.
    expect(wrapper.find(".editor__page").attributes("viewBox")).toBe("0 0 45 20");
    expect(wrapper.find(".editor__sheet-view").exists()).toBe(false);
    expect(wrapper.find("input[name='sheet_view']").element.checked).toBe(false);
    expect(wrapper.find(".editor__sheet-view-toggle").text()).toContain(
      "Show the whole sheet (6 labels)",
    );
    expect(wrapper.find(".editor__canvas-note").text()).toContain(
      "The canvas shows one label of the stock.",
    );

    await wrapper.find("input[name='sheet_view']").setValue(true);
    await flushPromises();

    expect(wrapper.find(".editor__page").exists()).toBe(false);
    const view = wrapper.find(".editor__sheet-view");
    expect(view.attributes("viewBox")).toBe("0 0 101 76");
    const frames = wrapper.findAll(".editor__label-frame");
    expect(frames).toHaveLength(6);
    const boxes = frames.map((frame) => frame.find(".editor__label-box"));
    // §5.2: the first label starts at the margins, the next column one
    // horizontal pitch right and the next row one vertical pitch down.
    expect(boxes[0].attributes("x")).toBe("5");
    expect(boxes[0].attributes("y")).toBe("4");
    expect(boxes[1].attributes("x")).toBe("53");
    expect(boxes[1].attributes("y")).toBe("4");
    expect(frames[2].attributes("data-row")).toBe("1");
    expect(frames[2].attributes("data-column")).toBe("0");
    expect(boxes[2].attributes("y")).toBe("28");
    expect(boxes[4].attributes("y")).toBe("52");
    expect(boxes[0].attributes("width")).toBe("45");
    expect(boxes[0].attributes("height")).toBe("20");
    // Each label draws the three objects of the fixture, read-only and inside
    // the clip that keeps them inside the label frame.
    expect(frames[0].findAll(".editor__figure--readonly")).toHaveLength(3);
    expect(wrapper.findAll(".editor__figure--readonly")).toHaveLength(18);
    expect(wrapper.find(".editor__sheet-view .editor__resize").exists()).toBe(false);

    expect(wrapper.find(".editor__canvas-note").text()).toContain(
      "The sheet view draws all 6 labels on the 101 × 76 mm page: 3 rows by 2 columns",
    );
    expect(wrapper.find(".editor__canvas-note--outside").exists()).toBe(false);

    // Turning the view off returns to the interactive one-label canvas.
    await wrapper.find("input[name='sheet_view']").setValue(false);
    await flushPromises();
    expect(wrapper.find(".editor__page").exists()).toBe(true);
    expect(wrapper.find(".editor__sheet-view").exists()).toBe(false);
  });

  it("marks labels that extend past the page edge and follows a stock change", async () => {
    // On the fixture's 100 × 60 mm page, row 3 of SHEET ends at 72 mm down.
    fetches(answer({ body: template({ document: withStock(SHEET) }) }));
    const wrapper = await mounted();

    await open(wrapper);
    await wrapper.find("input[name='sheet_view']").setValue(true);
    await flushPromises();

    expect(wrapper.findAll(".editor__label-frame")).toHaveLength(6);
    const outside = wrapper.findAll(".editor__label-frame--outside");
    expect(outside).toHaveLength(2);
    expect(outside.map((frame) => frame.attributes("data-row"))).toEqual(["2", "2"]);
    expect(wrapper.find(".editor__canvas-note--outside").text()).toContain(
      "2 labels extend past the right or bottom edge of the page.",
    );

    // §5.2: a stock change redraws the sheet at the new count and pitch.
    await wrapper.find("input[name='stock_rows']").setValue("2");
    await flushPromises();
    expect(wrapper.findAll(".editor__label-frame")).toHaveLength(4);
    expect(wrapper.findAll(".editor__label-frame--outside")).toHaveLength(0);
    expect(wrapper.find(".editor__canvas-note--outside").exists()).toBe(false);
    expect(wrapper.find(".editor__canvas-note").text()).toContain(
      "2 rows by 2 columns",
    );
  });

  it("offers the sheet view only for a document with a stock", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    expect(wrapper.find("input[name='sheet_view']").exists()).toBe(false);
    expect(wrapper.find(".editor__page").exists()).toBe(true);
  });
});

describe("the label editor's stored stocks", () => {
  it("reads the stored stocks and puts the chosen grid into the document", async () => {
    // The document states its own page margin and an inline stock, both of which
    // §9.2 says the chosen stock replaces.
    const document = withStock(SHEET);
    document.page.margin = { left: 2, top: 2, right: 2, bottom: 2 };
    const fetch = fetches(
      answer({ body: template({ document }) }),
      answer({ body: stocksAnswer([AVERY]) }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await press(wrapper, "Read the stored stocks");

    expect(fetch.mock.calls[1][0]).toBe("/v1/stocks?page=1&page_size=100");
    expect(wrapper.find(".editor__sheet-note").text()).toContain(
      "Read the 1 stored stock.",
    );

    await wrapper.find("select[name='stored_stock']").setValue("avery_5160");
    await flushPromises();

    // §9.2.1 maps the stock's page and grid into the document's own fields.
    expect(wrapper.find("input[name='page_width']").element.value).toBe("216");
    expect(wrapper.find("input[name='page_height']").element.value).toBe("279");
    expect(wrapper.find("input[name='stock_rows']").element.value).toBe("10");
    expect(wrapper.find("input[name='stock_columns']").element.value).toBe("3");
    expect(wrapper.find("input[name='stock_width']").element.value).toBe("66.7");
    // The canvas draws one label of the stock that is now stated.
    expect(wrapper.find(".editor__page").attributes("viewBox")).toBe("0 0 66.7 25.4");
    expect(wrapper.find(".editor__sheet-note").text()).toContain(
      "Put the grid of Avery 5160 into the document: 10 × 3 labels of 66.7 × 25.4 mm on a 216 × 279 mm page.",
    );
    expect(wrapper.text()).toContain("Unsaved changes.");
    // The field goes back to its empty choice, so the next stock is chosen the same
    // way.
    expect(wrapper.find("select[name='stored_stock']").element.value).toBe("");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[2][1].body);
    expect(sent.page).toEqual({ width: 216, height: 279 });
    expect(sent.stock).toEqual({
      width: 66.7,
      height: 25.4,
      rows: 10,
      columns: 3,
      margin_left: 4.8,
      margin_top: 12.7,
      horizontal_pitch: 69.9,
      vertical_pitch: 25.4,
    });
    // §9.2.1 drops the StockSpec fields RenderSpec has no field for, and §9.2 rule
    // 4 discards the inline stock and the page the document stated.
    expect(sent.page).not.toHaveProperty("margin");
    expect(sent.layers).toHaveLength(2);
  });

  it("reads every page of the stored stocks", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({
        body: stocksAnswer([AVERY], { total_items: 2, total_pages: 2, has_next: true }),
      }),
      answer({
        body: stocksAnswer([ROLL], {
          page: 2,
          total_items: 2,
          total_pages: 2,
          has_previous: true,
        }),
      }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await press(wrapper, "Read the stored stocks");

    expect(fetch.mock.calls[2][0]).toBe("/v1/stocks?page=2&page_size=100");
    expect(
      wrapper
        .find("select[name='stored_stock']")
        .findAll("option")
        .map((option) => option.text()),
    ).toEqual([
      "Choose a stored stock",
      "Avery 5160 (avery_5160)",
      "Shipping 4x6 (shipping_4x6)",
    ]);
  });

  it("says so when the server stores no stock", async () => {
    fetches(answer({ body: template() }), answer({ body: stocksAnswer([]) }));
    const wrapper = await mounted();

    await open(wrapper);
    await press(wrapper, "Read the stored stocks");

    expect(wrapper.find(".editor__sheet-note").text()).toContain(
      "The server stores no stock.",
    );
    expect(wrapper.find("select[name='stored_stock']").exists()).toBe(false);
  });

  it("keeps the document when a stored stock does not state its grid", async () => {
    const broken = {
      ...AVERY,
      id: "no_grid",
      document: { ...AVERY.document, metadata: { id: "no_grid", name: "No grid" }, grid: {} },
    };
    fetches(answer({ body: template() }), answer({ body: stocksAnswer([broken]) }));
    const wrapper = await mounted();

    await open(wrapper);
    await press(wrapper, "Read the stored stocks");
    await wrapper.find("select[name='stored_stock']").setValue("no_grid");
    await flushPromises();

    expect(wrapper.find("input[name='page_width']").element.value).toBe("100");
    expect(wrapper.find(".editor__sheet-note").text()).toContain(
      "The stored stock's row count is not a value RenderSpec accepts",
    );
    expect(wrapper.text()).not.toContain("Unsaved changes.");
  });

  it("shows the reason a rejected read gives", async () => {
    fetches(
      answer({ body: template() }),
      answer({
        status: 500,
        body: {
          type: "about:blank",
          title: "Internal Server Error",
          status: 500,
          detail: "The stock catalog is not readable.",
        },
      }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await press(wrapper, "Read the stored stocks");

    expect(wrapper.find(".editor__sheet-note").text()).toContain(
      "The stock catalog is not readable.",
    );
    expect(wrapper.find("select[name='stored_stock']").exists()).toBe(false);
  });

  it("puts the grid of the stock a link named into the document it opens", async () => {
    const fetch = fetches(
      answer({ body: AVERY }),
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted("/editor?stock=avery_5160");
    await flushPromises();

    // The stocks screen links this stock, and no document is open yet, so the stock
    // waits until one is.
    expect(fetch.mock.calls[0][0]).toBe("/v1/stocks/avery_5160");
    expect(wrapper.find(".editor__pending-stock").text()).toContain(
      "The stock Avery 5160 is chosen.",
    );

    await open(wrapper);

    expect(fetch.mock.calls[1][0]).toBe("/v1/templates/shipping-label");
    expect(wrapper.find(".editor__pending-stock").exists()).toBe(false);
    expect(wrapper.find("input[name='page_width']").element.value).toBe("216");
    expect(wrapper.find("input[name='stock_columns']").element.value).toBe("3");
    expect(wrapper.find(".editor__sheet-note").text()).toContain(
      "Put the grid of Avery 5160 into the document: 10 × 3 labels of 66.7 × 25.4 mm on a 216 × 279 mm page.",
    );

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[2][1].body);
    expect(sent.page).toEqual({ width: 216, height: 279 });
    expect(sent.stock.rows).toBe(10);
    expect(sent.stock.vertical_pitch).toBe(25.4);
  });

  it("shows the reason a stock a link named could not be read", async () => {
    fetches(
      answer({
        status: 404,
        body: {
          title: "Not Found",
          status: 404,
          detail: "No stock is stored with the id gone.",
        },
      }),
    );
    const wrapper = await mounted("/editor?stock=gone");
    await flushPromises();

    expect(wrapper.find(".editor__problem").text()).toContain(
      "No stock is stored with the id gone.",
    );
    expect(wrapper.find(".editor__pending-stock").exists()).toBe(false);
  });
});

describe("the label editor's history", () => {
  it("undoes and redoes a change, and starts with both disabled", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    expect(button(wrapper, "Undo").element.disabled).toBe(true);
    expect(button(wrapper, "Redo").element.disabled).toBe(true);

    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("Edited");
    await flushPromises();
    expect(button(wrapper, "Undo").element.disabled).toBe(false);
    expect(wrapper.text()).toContain("Unsaved changes.");

    await press(wrapper, "Undo");
    // No object stays selected, because the restored document has other objects.
    expect(wrapper.find(".editor__subject").exists()).toBe(false);
    expect(wrapper.find(".editor__history").text()).toContain("Undid the last change");
    // The document matches the stored one again, so it is not dirty.
    expect(wrapper.text()).not.toContain("Unsaved changes.");
    expect(button(wrapper, "Undo").element.disabled).toBe(true);
    expect(button(wrapper, "Redo").element.disabled).toBe(false);

    await press(wrapper, "Validate");
    const undone = JSON.parse(fetch.mock.calls[1][1].body);
    expect(undone.layers[1].objects[0].content).toBe("OpenLabel");

    await press(wrapper, "Redo");
    expect(wrapper.find(".editor__history").text()).toContain("Redid the change");
    expect(wrapper.text()).toContain("Unsaved changes.");
    await press(wrapper, "Validate");
    const redone = JSON.parse(fetch.mock.calls[2][1].body);
    expect(redone.layers[1].objects[0].content).toBe("Edited");
  });

  it("steps back through several changes, and a new change clears redo", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("A");
    await flushPromises();
    await wrapper.find("#object-content").setValue("AB");
    await flushPromises();

    await press(wrapper, "Undo");
    await selectObject(wrapper, "title");
    expect(wrapper.find("#object-content").element.value).toBe("A");

    await press(wrapper, "Undo");
    await selectObject(wrapper, "title");
    expect(wrapper.find("#object-content").element.value).toBe("OpenLabel");
    expect(button(wrapper, "Undo").element.disabled).toBe(true);

    await press(wrapper, "Redo");
    await selectObject(wrapper, "title");
    expect(wrapper.find("#object-content").element.value).toBe("A");

    // A new change drops the redo path.
    await wrapper.find("#object-content").setValue("B");
    await flushPromises();
    expect(button(wrapper, "Redo").element.disabled).toBe(true);

    await press(wrapper, "Undo");
    await selectObject(wrapper, "title");
    expect(wrapper.find("#object-content").element.value).toBe("A");
  });

  it("undoes a canvas drag in one step", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    expect(wrapper.find("#object-x").element.value).toBe("5");

    await dragFigure(wrapper, "layers[1].objects[0]", [100, 100], [200, 150]);
    await selectObject(wrapper, "title");
    expect(Number(wrapper.find("#object-x").element.value)).toBeGreaterThan(5);

    await press(wrapper, "Undo");
    await selectObject(wrapper, "title");
    expect(wrapper.find("#object-x").element.value).toBe("5");
    expect(wrapper.find("#object-y").element.value).toBe("5");
    expect(button(wrapper, "Undo").element.disabled).toBe(true);
  });

  it("clears the history when another template opens", async () => {
    const second = template({
      id: "second",
      document: { ...renderSpec(), id: "second", name: "Second label" },
    });
    fetches(
      answer({ body: template() }),
      answer({ body: second }),
      answer({ body: template() }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("Changed");
    await flushPromises();
    expect(button(wrapper, "Undo").element.disabled).toBe(false);

    await open(wrapper, "second");
    await button(wrapper, "Open it and discard the changes").trigger("click");
    await flushPromises();

    expect(wrapper.find("h2").text()).toBe("Second label");
    expect(button(wrapper, "Undo").element.disabled).toBe(true);
    expect(button(wrapper, "Redo").element.disabled).toBe(true);

    // Opening another template also drops a redo step the screen held.
    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("Again");
    await flushPromises();
    await press(wrapper, "Undo");
    expect(button(wrapper, "Redo").element.disabled).toBe(false);
    await open(wrapper, "shipping-label");
    expect(wrapper.find("h2").text()).toBe("Shipping label");
    expect(button(wrapper, "Undo").element.disabled).toBe(true);
    expect(button(wrapper, "Redo").element.disabled).toBe(true);
  });

  it("clears the history when the document is saved", async () => {
    const stored = renderSpec();
    stored.layers[1].objects[0].content = "Edited";
    fetches(
      answer({ body: template() }),
      answer({
        body: template({ updated_at: "2026-06-27T09:00:00Z", document: stored }),
      }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("Edited");
    await flushPromises();
    expect(button(wrapper, "Undo").element.disabled).toBe(false);

    await press(wrapper, "Save");

    expect(wrapper.text()).toContain("Saved.");
    expect(button(wrapper, "Undo").element.disabled).toBe(true);
    expect(button(wrapper, "Redo").element.disabled).toBe(true);

    // A change after the save is undoable back to the saved document.
    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("Again");
    await flushPromises();
    await press(wrapper, "Undo");
    await selectObject(wrapper, "title");
    expect(wrapper.find("#object-content").element.value).toBe("Edited");
  });
});

describe("the label editor's duplicate", () => {
  it("duplicates the selected object in its place with a new id and an offset", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await press(wrapper, "Duplicate this object");

    expect(wrapper.find(".editor__subject").text()).toContain("title_copy");
    expect(wrapper.findAll(".editor__object")).toHaveLength(5);
    expect(wrapper.find(".editor__edit-note").text()).toContain(
      "Duplicated title as title_copy",
    );
    expect(wrapper.text()).toContain("Unsaved changes.");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].objects[0].id).toBe("title");
    expect(sent.layers[1].objects[1]).toEqual({
      id: "title_copy",
      type: "text",
      x: 7,
      y: 7,
      content: "OpenLabel",
      font_size: 12,
    });
    expect(sent.layers[1].objects[2].id).toBe("codes");
  });

  it("gives a second copy the next unused id", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await press(wrapper, "Duplicate this object");
    // The copy is selected, so the next press copies the copy.
    expect(wrapper.find(".editor__subject").text()).toContain("title_copy");
    await press(wrapper, "Duplicate this object");

    expect(wrapper.find(".editor__subject").text()).toContain("title_copy_2");
    expect(wrapper.find("#object-x").element.value).toBe("9");
    expect(wrapper.find("#object-y").element.value).toBe("9");
    const ids = wrapper
      .findAll(".editor__object")
      .map((item) => item.find("strong").text());
    expect(ids.filter((id) => id.startsWith("title"))).toEqual([
      "title",
      "title_copy",
      "title_copy_2",
    ]);
  });

  it("duplicates a group with a new id for it and for each child", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "codes");
    await press(wrapper, "Duplicate this object");
    expect(wrapper.find(".editor__subject").text()).toContain("codes_copy");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].objects[2]).toEqual({
      id: "codes_copy",
      type: "group",
      x: 2,
      y: 2,
      objects: [
        {
          id: "shipping.barcode_copy",
          type: "barcode",
          x: 5,
          y: 30,
          content: "ABC-123",
          symbology: "code128",
          width: 40,
          height: 15,
        },
      ],
    });
  });

  it("duplicates a group's child inside the same group", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "shipping.barcode");
    await press(wrapper, "Duplicate this object");

    expect(wrapper.find(".editor__subject").text()).toContain(
      "shipping.barcode_copy",
    );
    expect(wrapper.find(".editor__subject").text()).toContain(
      "layers[1].objects[1].objects[1]",
    );
    expect(wrapper.find("#object-x").element.value).toBe("7");
    expect(wrapper.find("#object-y").element.value).toBe("32");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.layers[1].objects[1].objects.map((object) => object.id)).toEqual([
      "shipping.barcode",
      "shipping.barcode_copy",
    ]);
  });
});

describe("the label editor's document and output", () => {
  it("edits the name and description and keeps a name the schema requires", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    expect(wrapper.find("h2").text()).toBe("Shipping label");
    expect(wrapper.find("input[name='document_name']").element.value).toBe(
      "Shipping label",
    );
    expect(wrapper.find("textarea[name='document_description']").element.value).toBe(
      "",
    );

    // §4.1: an empty name is refused and the field shows the stored name again.
    await wrapper.find("input[name='document_name']").setValue("");
    expect(wrapper.find("input[name='document_name']").element.value).toBe(
      "Shipping label",
    );
    expect(wrapper.find(".editor__document-note").text()).toContain(
      "RenderSpec requires a name for the document (§4.1), so the editor keeps its value.",
    );
    expect(wrapper.text()).not.toContain("Unsaved changes.");

    await wrapper.find("input[name='document_name']").setValue("Parcel label");
    expect(wrapper.find("h2").text()).toBe("Parcel label");
    await wrapper
      .find("textarea[name='document_description']")
      .setValue("A label for parcels.");
    expect(wrapper.find(".editor__document-note").text()).toContain(
      "Changed the document description.",
    );
    expect(wrapper.text()).toContain("Unsaved changes.");

    await press(wrapper, "Validate");
    let sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.name).toBe("Parcel label");
    expect(sent.description).toBe("A label for parcels.");

    // §4 holds the description as optional, so clearing it removes the property.
    await wrapper.find("textarea[name='document_description']").setValue("");
    expect(wrapper.find(".editor__document-note").text()).toContain(
      "Removed the document description.",
    );
    await press(wrapper, "Validate");
    sent = JSON.parse(fetch.mock.calls[2][1].body);
    expect(sent.name).toBe("Parcel label");
    expect(sent).not.toHaveProperty("description");
  });

  it("edits the output options and removes one cleared back to its default", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ body: { valid: true } }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    expect(wrapper.find("select[name='output_format']").element.value).toBe("");
    expect(wrapper.find("select[name='output_color_space']").element.value).toBe("");
    expect(wrapper.find("select[name='output_pdf_version']").element.value).toBe("");
    expect(wrapper.find("input[name='output_resolution_dpi']").element.value).toBe("");
    // §4.2: both boolean options default to true when the document states nothing.
    expect(wrapper.find("input[name='output_embed_fonts']").element.checked).toBe(true);
    expect(wrapper.find("input[name='output_compress']").element.checked).toBe(true);

    await wrapper.find("select[name='output_format']").setValue("postscript");
    await wrapper.find("select[name='output_color_space']").setValue("cmyk");
    await wrapper.find("select[name='output_pdf_version']").setValue("1.6");
    await wrapper.find("input[name='output_resolution_dpi']").setValue("600");

    // §4.2: a resolution below 72 dpi, or not a whole number, is refused.
    await wrapper.find("input[name='output_resolution_dpi']").setValue("100.5");
    expect(wrapper.find("input[name='output_resolution_dpi']").element.value).toBe(
      "600",
    );
    expect(wrapper.find(".editor__document-note").text()).toContain(
      "RenderSpec requires an output resolution of 72 dpi or more as a whole number (§4.2), so the editor keeps its value.",
    );
    await wrapper.find("input[name='output_resolution_dpi']").setValue("60");
    expect(wrapper.find("input[name='output_resolution_dpi']").element.value).toBe(
      "600",
    );

    await wrapper.find("input[name='output_embed_fonts']").setValue(false);
    expect(wrapper.find("input[name='output_embed_fonts']").element.checked).toBe(false);
    expect(wrapper.find(".editor__document-note").text()).toContain(
      "Set the output embed_fonts to false.",
    );
    await wrapper.find("input[name='output_compress']").setValue(false);
    expect(wrapper.text()).toContain("Unsaved changes.");

    await press(wrapper, "Validate");
    let sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.output).toEqual({
      format: "postscript",
      color_space: "cmyk",
      pdf_version: "1.6",
      resolution_dpi: 600,
      embed_fonts: false,
      compress: false,
    });

    // A cleared option is removed, and the last one removed drops `output`.
    await wrapper.find("select[name='output_format']").setValue("");
    await wrapper.find("select[name='output_color_space']").setValue("");
    await wrapper.find("select[name='output_pdf_version']").setValue("");
    await wrapper.find("input[name='output_resolution_dpi']").setValue("");
    await wrapper.find("input[name='output_embed_fonts']").setValue(true);
    expect(wrapper.find("input[name='output_embed_fonts']").element.checked).toBe(true);
    await wrapper.find("input[name='output_compress']").setValue(true);

    await press(wrapper, "Validate");
    sent = JSON.parse(fetch.mock.calls[2][1].body);
    expect(sent).not.toHaveProperty("output");
    expect(wrapper.find("input[name='output_embed_fonts']").element.checked).toBe(true);
    expect(wrapper.find("input[name='output_compress']").element.checked).toBe(true);
  });
});

describe("the label editor's data rows", () => {
  /** The fixture with `{{name}}` in the text and `{{sku}}` in the barcode content. */
  function variableDocument(rows) {
    const document = renderSpec();
    document.layers[1].objects[0].content = "Hello {{name}}";
    document.layers[1].objects[1].objects[0].content = "{{sku}}";
    if (rows) {
      document.data = rows;
    }
    return document;
  }

  async function addDataRow(wrapper, values) {
    for (const [column, value] of Object.entries(values)) {
      await wrapper.find(`input[name='data_${column}']`).setValue(value);
    }
    await wrapper.find(".editor__data-add").trigger("submit");
    await flushPromises();
  }

  async function importCsv(wrapper, text) {
    await wrapper.find("textarea[name='data_csv']").setValue(text);
    await wrapper.find(".editor__data-csv").trigger("submit");
    await flushPromises();
  }

  it("adds a row for every variable the content names and removes rows", async () => {
    const fetch = fetches(
      answer({ body: template({ document: variableDocument() }) }),
      answer({ body: { valid: true } }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    expect(wrapper.find(".editor__data-rows").exists()).toBe(false);
    // §10.1: the content names name and sku, so Add asks for both.
    expect(wrapper.find("input[name='data_name']").exists()).toBe(true);
    expect(wrapper.find("input[name='data_sku']").exists()).toBe(true);

    await addDataRow(wrapper, { name: "Jane Doe", sku: "A-100" });
    expect(wrapper.find(".editor__data-note").text()).toContain(
      "Added data row 1: name=Jane Doe, sku=A-100.",
    );
    expect(wrapper.findAll(".editor__data-row")).toHaveLength(1);
    expect(wrapper.text()).toContain("Unsaved changes.");
    expect(wrapper.find("input[name='data_name']").element.value).toBe("");

    await addDataRow(wrapper, { name: "Bob", sku: "B-200" });
    expect(wrapper.findAll(".editor__data-row")).toHaveLength(2);

    // The chosen preview row resets when a row leaves, because the indices move.
    await wrapper.find("select[name='preview_row']").setValue("1");
    await flushPromises();
    await wrapper.findAll(".editor__data-row button")[0].trigger("click");
    await flushPromises();
    expect(wrapper.find(".editor__data-note").text()).toContain(
      "Removed data row 1.",
    );
    expect(wrapper.findAll(".editor__data-row")).toHaveLength(1);
    expect(wrapper.find(".editor__data-row").text()).toContain(
      "name=Bob, sku=B-200",
    );
    expect(wrapper.find("select[name='preview_row']").element.value).toBe("");

    await press(wrapper, "Validate");
    let sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.data).toEqual([{ name: "Bob", sku: "B-200" }]);

    await wrapper.findAll(".editor__data-row button")[0].trigger("click");
    await flushPromises();
    // §4 holds `data` as optional, so the last row drops the list.
    await press(wrapper, "Validate");
    sent = JSON.parse(fetch.mock.calls[2][1].body);
    expect(sent).not.toHaveProperty("data");
    expect(wrapper.find("select[name='preview_row']").exists()).toBe(false);
  });

  it("adds a first row from a variable name when the content names none", async () => {
    fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    expect(wrapper.find("input[name='data_name']").exists()).toBe(false);
    await wrapper.find(".editor__data-add").trigger("submit");
    await flushPromises();
    expect(wrapper.find(".editor__data-note").text()).toContain(
      "Name the variable this row holds",
    );

    await wrapper.find("input[name='data_variable']").setValue("title");
    await wrapper.find("input[name='data_value']").setValue("OpenLabel");
    await wrapper.find(".editor__data-add").trigger("submit");
    await flushPromises();
    expect(wrapper.find(".editor__data-row").text()).toContain("title=OpenLabel");
    // The new key becomes a column of the add form.
    expect(wrapper.find("input[name='data_title']").exists()).toBe(true);
    expect(wrapper.find("input[name='data_variable']").exists()).toBe(false);
  });

  it("imports rows from CSV, with quoted values, and replaces the rows", async () => {
    const fetch = fetches(
      answer({ body: template({ document: variableDocument() }) }),
      answer({ body: { valid: true } }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await importCsv(
      wrapper,
      'name,sku\r\nJane Doe,A-100\r\n"Smith, John","B-""2"""\r\n',
    );
    expect(wrapper.find(".editor__data-note").text()).toContain(
      "Imported 2 data rows from CSV.",
    );
    const rows = wrapper.findAll(".editor__data-row");
    expect(rows).toHaveLength(2);
    expect(rows[0].text()).toContain("name=Jane Doe, sku=A-100");
    expect(rows[1].text()).toContain('name=Smith, John, sku=B-"2"');
    expect(wrapper.find("textarea[name='data_csv']").element.value).toBe("");

    // A second import replaces the rows on screen.
    await importCsv(wrapper, "name,sku\nAnn,C-300\n");
    expect(wrapper.findAll(".editor__data-row")).toHaveLength(1);
    expect(wrapper.find(".editor__data-row").text()).toContain("Ann");

    await press(wrapper, "Validate");
    const sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.data).toEqual([{ name: "Ann", sku: "C-300" }]);
  });

  it("refuses CSV text the document cannot hold and keeps the rows", async () => {
    fetches(
      answer({
        body: template({
          document: variableDocument([{ name: "Jane", sku: "A-1" }]),
        }),
      }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await importCsv(wrapper, "name,sku\n");
    expect(wrapper.find(".editor__data-note").text()).toContain(
      "CSV needs a header row and at least one data row.",
    );

    await importCsv(wrapper, "name,name\nJane,A-1\n");
    expect(wrapper.find(".editor__data-note").text()).toContain(
      "CSV column names must be unique.",
    );

    await importCsv(wrapper, "name,sku\nJane\n");
    expect(wrapper.find(".editor__data-note").text()).toContain(
      "CSV row 2 has 1 value, but the header names 2 columns.",
    );

    await importCsv(wrapper, 'name,sku\n"Jane,A-1\n');
    expect(wrapper.find(".editor__data-note").text()).toContain(
      "The CSV has a quoted value that is not closed.",
    );

    // A refused import left the stored row as it was.
    expect(wrapper.findAll(".editor__data-row")).toHaveLength(1);
    expect(wrapper.find(".editor__data-row").text()).toContain(
      "name=Jane, sku=A-1",
    );
    expect(wrapper.text()).not.toContain("Unsaved changes.");
  });
});

describe("the label editor's draft autosave", () => {
  const DRAFT_KEY = "openlabelserver.editor.draft.shipping-label";

  it("stores unsaved edits as a draft and offers to restore them when the template opens again", async () => {
    const fetch = fetches(answer({ body: template() }), answer({ body: template() }));
    const first = await mounted();

    await open(first);
    await selectObject(first, "title");
    await first.find("#object-content").setValue("Draft title");
    await flushPromises();

    const stored = JSON.parse(window.localStorage.getItem(DRAFT_KEY));
    expect(stored.id).toBe("shipping-label");
    expect(stored.document.layers[1].objects[0].content).toBe("Draft title");
    expect(Number.isNaN(Date.parse(stored.saved_at))).toBe(false);

    // A reload or a closed tab loses the screen, but not the draft.
    first.unmount();
    const second = await mounted();
    await open(second);

    expect(fetch).toHaveBeenCalledTimes(2);
    expect(second.find(".editor__draft").exists()).toBe(true);
    expect(second.find(".editor__draft").text()).toContain(
      "A draft of the template shipping-label with unsaved changes is saved in this browser",
    );
    // The stored template shows until the writer restores the draft.
    expect(second.find("h2").text()).toBe("Shipping label");
    await selectObject(second, "title");
    expect(second.find("#object-content").element.value).toBe("OpenLabel");

    await press(second, "Restore the draft");
    expect(second.find(".editor__draft").exists()).toBe(false);
    expect(second.find(".editor__draft-note").text()).toContain(
      "Restored the draft saved in this browser. Save stores it in the template.",
    );
    expect(second.text()).toContain("Unsaved changes.");
    // The restored draft is the baseline of a fresh history.
    expect(button(second, "Undo").element.disabled).toBe(true);
    expect(button(second, "Redo").element.disabled).toBe(true);
    await selectObject(second, "title");
    expect(second.find("#object-content").element.value).toBe("Draft title");
    // The draft stays in the browser until it is saved, discarded or changed.
    expect(JSON.parse(window.localStorage.getItem(DRAFT_KEY)).document.layers[1].objects[0].content).toBe(
      "Draft title",
    );
  });

  it("discards the offered draft, keeps the stored template and removes the draft", async () => {
    fetches(answer({ body: template() }), answer({ body: template() }));
    const first = await mounted();
    await open(first);
    await selectObject(first, "title");
    await first.find("#object-content").setValue("Draft title");
    await flushPromises();
    first.unmount();

    const second = await mounted();
    await open(second);
    expect(second.find(".editor__draft").exists()).toBe(true);

    await press(second, "Discard the draft");

    expect(second.find(".editor__draft").exists()).toBe(false);
    expect(second.find(".editor__draft-note").text()).toContain(
      "Discarded the draft saved in this browser. The template on screen is the stored one.",
    );
    expect(window.localStorage.getItem(DRAFT_KEY)).toBeNull();
    expect(second.text()).not.toContain("Unsaved changes.");
    await selectObject(second, "title");
    expect(second.find("#object-content").element.value).toBe("OpenLabel");
  });

  it("clears the draft when undo returns to the stored document and when Save stores it", async () => {
    const stored = renderSpec();
    stored.layers[1].objects[0].content = "Saved title";
    fetches(
      answer({ body: template() }),
      answer({
        body: template({ updated_at: "2026-06-27T09:00:00Z", document: stored }),
      }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("Changed");
    await flushPromises();
    expect(window.localStorage.getItem(DRAFT_KEY)).not.toBeNull();

    // Undo puts back the stored document, so there is nothing left to restore.
    await press(wrapper, "Undo");
    expect(window.localStorage.getItem(DRAFT_KEY)).toBeNull();
    expect(wrapper.text()).not.toContain("Unsaved changes.");

    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("Saved title");
    await flushPromises();
    expect(window.localStorage.getItem(DRAFT_KEY)).not.toBeNull();

    await press(wrapper, "Save");
    expect(wrapper.text()).toContain("Saved.");
    expect(window.localStorage.getItem(DRAFT_KEY)).toBeNull();
  });

  it("keeps a separate draft for each template", async () => {
    const draft = renderSpec();
    draft.layers[1].objects[0].content = "Draft title";
    window.localStorage.setItem(
      DRAFT_KEY,
      JSON.stringify({ id: "shipping-label", saved_at: "2026-12-16T10:00:00.000Z", document: draft }),
    );
    fetches(
      answer({
        body: template({
          id: "second",
          document: { ...renderSpec(), id: "second", name: "Second label" },
        }),
      }),
      answer({ body: template() }),
    );
    const wrapper = await mounted();

    // Opening another template does not offer or remove this template's draft.
    await open(wrapper, "second");
    expect(wrapper.find(".editor__draft").exists()).toBe(false);
    expect(window.localStorage.getItem(DRAFT_KEY)).not.toBeNull();

    await open(wrapper, "shipping-label");
    expect(wrapper.find(".editor__draft").exists()).toBe(true);
    expect(wrapper.find(".editor__draft").text()).toContain("shipping-label");
  });

  it("removes the draft when the writer discards the changes to open another template", async () => {
    fetches(
      answer({ body: template() }),
      answer({
        body: template({
          id: "second",
          document: { ...renderSpec(), id: "second", name: "Second label" },
        }),
      }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("Changed");
    await flushPromises();
    expect(window.localStorage.getItem(DRAFT_KEY)).not.toBeNull();

    await open(wrapper, "second");
    await press(wrapper, "Open it and discard the changes");

    expect(window.localStorage.getItem(DRAFT_KEY)).toBeNull();
    expect(wrapper.find("h2").text()).toBe("Second label");
    expect(wrapper.find(".editor__draft").exists()).toBe(false);
  });
});

describe("the label editor's preview", () => {
  beforeEach(() => {
    // `setImmediate` stays real, so `flushPromises` still settles while the
    // screen's poll interval is the only faked timer.
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    URL.createObjectURL = vi.fn(() => "blob:editor");
    URL.revokeObjectURL = vi.fn();
  });

  afterEach(() => {
    delete URL.createObjectURL;
    delete URL.revokeObjectURL;
  });

  async function showPage(wrapper, responses) {
    fetches(answer({ body: template() }), ...responses);
    await open(wrapper);
    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("Edited");
    await press(wrapper, "Preview");
    await advance();
    await advance();
  }

  /** Turn the Live preview checkbox on, as a writer does. */
  async function liveOn(wrapper) {
    await wrapper.find("input[name='live_preview']").setValue(true);
  }

  it("renders the document on screen as a render job and shows the page beside the form", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ status: 202, body: job() }),
      answer({ body: job({ status: "processing" }) }),
      answer({ body: job({ status: "completed" }) }),
      answer({ type: "application/pdf", file: "%PDF-1.7" }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("Edited");
    await press(wrapper, "Preview");
    await advance();
    await advance();

    expect(fetch).toHaveBeenCalledTimes(5);
    const [target, init] = fetch.mock.calls[1];
    expect(target).toBe("/v1/render-jobs");
    expect(init.method).toBe("POST");
    const sent = JSON.parse(init.body);
    expect(sent).not.toHaveProperty("template_id");
    expect(sent.document.layers[1].objects[0].content).toBe("Edited");
    expect(sent.output).toEqual({ format: "pdf" });
    expect(fetch.mock.calls[2][0]).toBe("/v1/render-jobs/rnd_7f3a9b2c");
    expect(fetch.mock.calls[4][0]).toBe("/v1/render-jobs/rnd_7f3a9b2c/output");

    const frame = wrapper.find("iframe");
    expect(frame.attributes("src")).toBe("blob:editor");
    const link = wrapper.find(".editor__preview a");
    expect(link.attributes("href")).toBe("blob:editor");
    expect(link.attributes("download")).toBe("rnd_7f3a9b2c.pdf");
  });

  it("sends the chosen data row as the job's data", async () => {
    const document = renderSpec();
    document.layers[1].objects[0].content = "Hello {{name}}";
    document.data = [{ name: "Jane" }, { name: "Bob" }];
    const fetch = fetches(
      answer({ body: template({ document }) }),
      answer({ status: 202, body: job({ status: "completed" }) }),
      answer({ type: "application/pdf", file: "%PDF-1.7" }),
      answer({ status: 202, body: job({ id: "rnd_bbbb2222", status: "completed" }) }),
      answer({ type: "application/pdf", file: "%PDF-1.8" }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await wrapper.find("select[name='preview_row']").setValue("1");
    await flushPromises();
    await press(wrapper, "Preview");
    await advance();
    await advance();

    let sent = JSON.parse(fetch.mock.calls[1][1].body);
    // API §9.2.2 rule 3: the job's `data` replaces the document's rows.
    expect(sent.data).toEqual([{ name: "Bob" }]);
    expect(sent.document.data).toEqual([{ name: "Jane" }, { name: "Bob" }]);
    expect(sent.output).toEqual({ format: "pdf" });
    expect(wrapper.find("iframe").exists()).toBe(true);

    // Choosing another row drops the page that showed the old row.
    await wrapper.find("select[name='preview_row']").setValue("");
    await flushPromises();
    expect(wrapper.find("iframe").exists()).toBe(false);

    await press(wrapper, "Preview");
    await advance();
    await advance();
    sent = JSON.parse(fetch.mock.calls[3][1].body);
    expect(sent).not.toHaveProperty("data");
    expect(sent.document.data).toEqual([{ name: "Jane" }, { name: "Bob" }]);
  });

  it("renders the chosen data row after the live wait, and again on a new choice", async () => {
    const document = renderSpec();
    document.data = [{ name: "Jane" }, { name: "Bob" }];
    const fetch = fetches(
      answer({ body: template({ document }) }),
      answer({ status: 202, body: job({ status: "completed" }) }),
      answer({ type: "application/pdf", file: "%PDF-1.7" }),
      answer({ status: 202, body: job({ id: "rnd_bbbb2222", status: "completed" }) }),
      answer({ type: "application/pdf", file: "%PDF-1.8" }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await liveOn(wrapper);
    await wrapper.find("select[name='preview_row']").setValue("0");
    await advance(600);

    let sent = JSON.parse(fetch.mock.calls[1][1].body);
    expect(sent.data).toEqual([{ name: "Jane" }]);
    expect(wrapper.find("iframe").exists()).toBe(true);

    await wrapper.find("select[name='preview_row']").setValue("");
    await advance(600);
    sent = JSON.parse(fetch.mock.calls[3][1].body);
    expect(sent).not.toHaveProperty("data");
  });

  it("submits a fresh job each time it is asked and releases the page before", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ status: 202, body: job({ status: "completed" }) }),
      answer({ type: "application/pdf", file: "%PDF-1.7" }),
      answer({ status: 202, body: job({ id: "rnd_aaaa1111", status: "completed" }) }),
      answer({ type: "application/pdf", file: "%PDF-1.8" }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await press(wrapper, "Preview");
    await press(wrapper, "Preview");

    const posts = fetch.mock.calls.filter(([, init]) => init?.method === "POST");
    expect(posts).toHaveLength(2);
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:editor");
    const link = wrapper.find(".editor__preview a");
    expect(link.attributes("download")).toBe("rnd_aaaa1111.pdf");
  });

  it("drops the page when the document changes, because it showed the old one", async () => {
    const wrapper = await mounted();
    await showPage(wrapper, [
      answer({ status: 202, body: job({ status: "completed" }) }),
      answer({ type: "application/pdf", file: "%PDF-1.7" }),
    ]);

    expect(wrapper.find("iframe").exists()).toBe(true);

    await wrapper.find("#object-content").setValue("Edited again");

    expect(wrapper.find("iframe").exists()).toBe(false);
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:editor");
    expect(wrapper.text()).toContain("Press Preview to render the document on screen.");
  });

  it("keeps the page when a cleared required property is refused", async () => {
    const wrapper = await mounted();
    await showPage(wrapper, [
      answer({ status: 202, body: job({ status: "completed" }) }),
      answer({ type: "application/pdf", file: "%PDF-1.7" }),
    ]);

    await wrapper.find("#object-content").setValue("");
    await flushPromises();

    expect(wrapper.find("#object-content").element.value).toBe("Edited");
    expect(wrapper.find("iframe").exists()).toBe(true);
  });

  it("shows the error a failed job carries and shows no page", async () => {
    const wrapper = await mounted();
    await showPage(wrapper, [
      answer({ status: 202, body: job() }),
      answer({
        body: job({
          status: "failed",
          error: {
            type: "https://openlabelserver.org/errors/render-failed",
            message: "The label could not be rendered.",
            detail: "Object title lies outside the page.",
          },
        }),
      }),
    ]);

    const alert = wrapper.find("[role='alert']");
    expect(alert.text()).toContain("The label could not be rendered.");
    expect(alert.text()).toContain("Object title lies outside the page.");
    expect(wrapper.find("iframe").exists()).toBe(false);
  });

  it("shows the reasons a rejected submission gives", async () => {
    const detail = "The document failed schema validation.";
    const wrapper = await mounted();
    await showPage(wrapper, [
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
              field: "document.layers[1].objects[0].content",
              code: "required",
              message: "is required",
            },
          ],
        },
      }),
    ]);

    const alert = wrapper.find("[role='alert']");
    expect(alert.text()).toContain(detail);
    expect(alert.text()).toContain("is required");
    expect(wrapper.find("iframe").exists()).toBe(false);
  });

  it("stops following the job when the screen is left", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ status: 202, body: job() }),
      answer({ body: job({ status: "processing" }) }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await press(wrapper, "Preview");
    await advance();
    expect(fetch).toHaveBeenCalledTimes(3);

    wrapper.unmount();
    await advance();

    expect(fetch).toHaveBeenCalledTimes(3);
  });

  it("renders the page after the typing pauses when live preview is on", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ status: 202, body: job({ id: "rnd_live0001", status: "completed" }) }),
      answer({ type: "application/pdf", file: "%PDF-1.7" }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await liveOn(wrapper);
    await wrapper.find("#object-content").setValue("Live");
    expect(fetch).toHaveBeenCalledTimes(1);

    // A pause shorter than the wait starts it again, so typing makes one job.
    await advance(300);
    await wrapper.find("#object-content").setValue("Live edit");
    await advance(300);
    expect(fetch).toHaveBeenCalledTimes(1);

    await advance(300);
    expect(fetch).toHaveBeenCalledTimes(3);
    const [target, init] = fetch.mock.calls[1];
    expect(target).toBe("/v1/render-jobs");
    expect(init.method).toBe("POST");
    const sent = JSON.parse(init.body);
    expect(sent.document.layers[1].objects[0].content).toBe("Live edit");
    expect(wrapper.find("iframe").attributes("src")).toBe("blob:editor");
    expect(wrapper.find(".editor__preview a").attributes("download")).toBe(
      "rnd_live0001.pdf",
    );
  });

  it("ignores a stale job whose poll answers after a live change", async () => {
    const fetch = vi.fn();
    fetch.mockResolvedValueOnce(answer({ body: template() }));
    fetch.mockResolvedValueOnce(
      answer({ status: 202, body: job({ id: "rnd_old", status: "queued" }) }),
    );
    let answerOld;
    fetch.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          answerOld = resolve;
        }),
    );
    fetch.mockResolvedValueOnce(
      answer({ status: 202, body: job({ id: "rnd_new", status: "queued" }) }),
    );
    fetch.mockResolvedValueOnce(
      answer({ body: job({ id: "rnd_new", status: "completed" }) }),
    );
    fetch.mockResolvedValueOnce(answer({ type: "application/pdf", file: "%PDF-1.8" }));
    vi.stubGlobal("fetch", fetch);
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await liveOn(wrapper);
    await wrapper.find("#object-content").setValue("First");
    await advance(600);
    await advance();
    expect(fetch).toHaveBeenCalledTimes(3);
    expect(fetch.mock.calls[2][0]).toBe("/v1/render-jobs/rnd_old");

    await wrapper.find("#object-content").setValue("Second");
    await advance(600);
    expect(fetch).toHaveBeenCalledTimes(4);
    expect(wrapper.find(".editor__preview-status").text()).toContain("rnd_new");

    // The older job answers now, and the screen keeps following the newer one.
    answerOld(answer({ body: job({ id: "rnd_old", status: "completed" }) }));
    await flushPromises();
    expect(wrapper.find(".editor__preview-status").text()).toContain("rnd_new");
    expect(wrapper.find(".editor__preview-status").text()).not.toContain("rnd_old");
    expect(fetch).toHaveBeenCalledTimes(4);

    await advance();
    expect(fetch).toHaveBeenCalledTimes(6);
    expect(fetch.mock.calls[4][0]).toBe("/v1/render-jobs/rnd_new");
    expect(fetch.mock.calls[5][0]).toBe("/v1/render-jobs/rnd_new/output");
    expect(wrapper.find(".editor__preview a").attributes("download")).toBe(
      "rnd_new.pdf",
    );
  });

  it("ignores a stale submission whose answer arrives after a newer render", async () => {
    const fetch = vi.fn();
    fetch.mockResolvedValueOnce(answer({ body: template() }));
    let answerOld;
    fetch.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          answerOld = resolve;
        }),
    );
    fetch.mockResolvedValueOnce(
      answer({ status: 202, body: job({ id: "rnd_new", status: "queued" }) }),
    );
    fetch.mockResolvedValueOnce(
      answer({ body: job({ id: "rnd_new", status: "completed" }) }),
    );
    fetch.mockResolvedValueOnce(answer({ type: "application/pdf", file: "%PDF-1.8" }));
    vi.stubGlobal("fetch", fetch);
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await liveOn(wrapper);
    await wrapper.find("#object-content").setValue("First");
    await advance(600);
    expect(fetch).toHaveBeenCalledTimes(2);

    await wrapper.find("#object-content").setValue("Second");
    await advance(600);
    expect(fetch).toHaveBeenCalledTimes(3);
    expect(wrapper.find(".editor__preview-status").text()).toContain("rnd_new");

    answerOld(answer({ status: 202, body: job({ id: "rnd_old", status: "completed" }) }));
    await flushPromises();
    expect(wrapper.find(".editor__preview-status").text()).toContain("rnd_new");
    expect(wrapper.find(".editor__preview-status").text()).not.toContain("rnd_old");
    expect(fetch).toHaveBeenCalledTimes(3);

    await advance();
    expect(fetch).toHaveBeenCalledTimes(5);
    expect(fetch.mock.calls[3][0]).toBe("/v1/render-jobs/rnd_new");
    expect(wrapper.find(".editor__preview a").attributes("download")).toBe(
      "rnd_new.pdf",
    );
  });

  it("renders nothing after a change while live preview is off", async () => {
    const fetch = fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await wrapper.find("#object-content").setValue("Edited");
    await advance(1000);

    expect(fetch).toHaveBeenCalledTimes(1);
    expect(wrapper.find("iframe").exists()).toBe(false);
    expect(wrapper.text()).toContain("Press Preview to render the document on screen.");
  });

  it("keeps the manual Preview button and cancels the waiting live render", async () => {
    const fetch = fetches(
      answer({ body: template() }),
      answer({ status: 202, body: job({ id: "rnd_manual1", status: "completed" }) }),
      answer({ type: "application/pdf", file: "%PDF-1.7" }),
    );
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await liveOn(wrapper);
    await wrapper.find("#object-content").setValue("Edited");
    await advance(300);
    await press(wrapper, "Preview");
    await advance(300);
    await advance();

    const posts = fetch.mock.calls.filter(([, init]) => init?.method === "POST");
    expect(posts).toHaveLength(1);
    expect(fetch).toHaveBeenCalledTimes(3);
    expect(wrapper.find(".editor__preview a").attributes("download")).toBe(
      "rnd_manual1.pdf",
    );
  });

  it("stops a waiting live render when the toggle turns off or the screen is left", async () => {
    const fetch = fetches(answer({ body: template() }));
    const wrapper = await mounted();

    await open(wrapper);
    await selectObject(wrapper, "title");
    await liveOn(wrapper);
    await wrapper.find("#object-content").setValue("Edited");
    await advance(300);
    await wrapper.find("input[name='live_preview']").setValue(false);
    await advance(1000);
    expect(fetch).toHaveBeenCalledTimes(1);

    await liveOn(wrapper);
    await wrapper.find("#object-content").setValue("Edited again");
    await advance(300);
    wrapper.unmount();
    await advance(1000);
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("opens the template the Library linked to", async () => {
    const fetch = fetches(answer({ body: template() }));
    const wrapper = await mounted("/editor?template=shipping-label");
    await flushPromises();

    expect(fetch).toHaveBeenCalledTimes(1);
    const [target, init] = fetch.mock.calls[0];
    expect(target).toBe("/v1/templates/shipping-label");
    expect(init.method).toBe("GET");
    expect(wrapper.find("input[name='template_id']").element.value).toBe("shipping-label");
    expect(wrapper.find("h2").text()).toBe("Shipping label");
    expect(wrapper.findAll(".editor__object")).toHaveLength(4);
  });

  it("opens no template when the path names none", async () => {
    const fetch = fetches(answer({ body: template() }));
    const wrapper = await mounted();
    await flushPromises();

    expect(fetch).not.toHaveBeenCalled();
    expect(wrapper.find("h2").exists()).toBe(false);
    expect(wrapper.find("input[name='template_id']").element.value).toBe("");
  });
});
