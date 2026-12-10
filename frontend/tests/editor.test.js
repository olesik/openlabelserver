import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import EditorView from "../src/views/EditorView.vue";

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

function answer({ status = 200, body = null, type = "application/json" } = {}) {
  const text = body === null ? "" : JSON.stringify(body);
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: "",
    headers: {
      get: (name) => (name.toLowerCase() === "content-type" ? type : null),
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

async function open(wrapper, id = "shipping-label") {
  await wrapper.find("input[name='template_id']").setValue(id);
  await wrapper.find("form").trigger("submit");
  await flushPromises();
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

async function press(wrapper, label) {
  await wrapper.findAll("button").find((button) => button.text() === label).trigger("click");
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
  vi.unstubAllGlobals();
});

describe("the label editor", () => {
  it("opens a stored template and lists the layers and objects it holds", async () => {
    const fetch = fetches(answer({ body: template() }));
    const wrapper = mount(EditorView);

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
    const wrapper = mount(EditorView);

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
    const wrapper = mount(EditorView);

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
    const wrapper = mount(EditorView);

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
    const wrapper = mount(EditorView);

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
    const wrapper = mount(EditorView);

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

  it("marks the properties the selected type requires", async () => {
    fetches(answer({ body: template() }));
    const wrapper = mount(EditorView);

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
    const wrapper = mount(EditorView);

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
    const wrapper = mount(EditorView);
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
    const wrapper = mount(EditorView);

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
    const wrapper = mount(EditorView);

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
    const wrapper = mount(EditorView);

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
    const wrapper = mount(EditorView);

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
    const wrapper = mount(EditorView);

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
    const wrapper = mount(EditorView);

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
    const wrapper = mount(EditorView);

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
    const wrapper = mount(EditorView);

    await open(wrapper);
    await createCopy(wrapper, "shipping-label-copy");
    expect(wrapper.text()).toContain("Created.");

    await selectObject(wrapper, "frame");
    await wrapper.find("#object-width").setValue("90");

    expect(wrapper.text()).not.toContain("Created.");
    expect(wrapper.text()).toContain("Unsaved changes.");
  });
});
