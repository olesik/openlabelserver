import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { routes } from "../src/router/index.js";
import CalibrationsView from "../src/views/CalibrationsView.vue";

function page(calibrations, { index = 1, count = calibrations.length, pages = 1 } = {}) {
  return {
    object: "list",
    data: calibrations,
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

// One Calibration resource as API §8.5 and CalibrationSpec §6 publish it.
function calibration(overrides = {}) {
  const document = {
    calibrationspec: "1.0",
    metadata: {
      id: "laser-sheet",
      name: "Laser sheet",
      description: "Laser correction.",
      tags: ["laser", "sheet"],
      created_at: "2026-06-26T10:00:00Z",
      updated_at: "2026-06-26T10:05:00Z",
      calibrated_by: "openlabelserver-calibration-wizard",
      calibration_method: "wizard",
    },
    printer: {
      identifier: "OfficeLaser-Main",
      make: "HP",
      model: "LaserJet Pro M404dn",
      connection: "network",
      driver: "hplip",
    },
    target: {
      stock_id: "avery_5160",
      page_format: "letter",
      media_type: "laser-sheet",
    },
    transform: {
      offset: { x: 0.5, y: -0.3 },
      scale: { x: 1.002, y: 0.998 },
      rotation: { angle: -0.35, origin: { x: 107.95, y: 139.7 } },
    },
    scope: "page",
    enabled: true,
  };
  return {
    id: document.metadata.id,
    object: "calibration",
    created_at: "2026-06-26T10:00:00Z",
    updated_at: "2026-06-26T10:05:00Z",
    document,
    ...overrides,
  };
}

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

function stock(overrides = {}) {
  return {
    id: "avery_5160",
    object: "stock",
    created_at: "2026-06-26T10:00:00Z",
    document: {
      stockspec: "1.0",
      metadata: { id: "avery_5160", name: "Avery 5160" },
      page: { width: 215.9, height: 279.4, format: "letter" },
      label: { width: 66.675, height: 25.4 },
      grid: { rows: 10, columns: 3 },
      margins: { left: 4.76, top: 12.7, right: 4.76, bottom: 12.7 },
      pitch: { horizontal: 69.85, vertical: 25.4 },
    },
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
  const found = wrapper
    .findAll("button")
    .find((candidate) => candidate.text() === text);
  if (!found) {
    throw new Error(`No button named ${text}.`);
  }
  return found;
}

/** Fill fields of the wizard by their `name`. */
async function fill(wrapper, fields) {
  for (const [name, value] of Object.entries(fields)) {
    const field = wrapper.find(`.calibrations__wizard [name='${name}']`);
    if (!field.exists()) {
      throw new Error(`No wizard field named ${name}.`);
    }
    if (field.element.type === "checkbox") {
      await field.setValue(Boolean(value));
    } else {
      await field.setValue(value);
    }
  }
}

/** Submit the wizard form and let the step change settle. */
async function advance(wrapper) {
  await wrapper.find(".calibrations__wizard").trigger("submit");
  await flushPromises();
}

async function mounted() {
  const router = createRouter({ history: createMemoryHistory(), routes });
  await router.push("/calibrations");
  await router.isReady();
  const wrapper = mount(CalibrationsView, { global: { plugins: [router] } });
  await flushPromises();
  return wrapper;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the calibration wizard", () => {
  it("lists the stored profiles with their printer, target and transform", async () => {
    const fetch = fetches(answer({ body: page([calibration()]) }));
    const wrapper = await mounted();

    expect(fetch).toHaveBeenCalledTimes(1);
    expect(fetch.mock.calls[0][0]).toBe("/v1/calibrations?page=1");

    const cells = wrapper.find("tbody tr").findAll("td").map((cell) => cell.text());
    expect(cells[0]).toBe("Laser sheet");
    expect(cells[1]).toBe("laser-sheet");
    expect(cells[2]).toBe("OfficeLaser-Main");
    expect(cells[3]).toBe("stock avery_5160, page letter, laser-sheet");
    expect(cells[4]).toBe("x 0.5 mm, y -0.3 mm");
    expect(cells[5]).toBe("x 1.002, y 0.998");
    expect(cells[6]).toBe("-0.35°, origin (107.95, 139.7) mm");
    expect(cells[7]).toBe("page");
    expect(cells[8]).toBe("Yes");
    expect(cells[9]).toBe("2026-06-26T10:05:00Z");
    expect(wrapper.text()).toContain("1 calibration profile.");
  });

  it("shows defaults and dashes for what a profile leaves out", async () => {
    const minimal = {
      id: "minimal",
      object: "calibration",
      created_at: "2026-06-26T09:00:00Z",
      document: {
        calibrationspec: "1.0",
        metadata: { id: "minimal", name: "Minimal" },
        printer: { identifier: "Printer-A" },
        transform: {},
      },
    };
    const uniform = {
      id: "uniform",
      object: "calibration",
      created_at: "2026-06-26T09:00:00Z",
      updated_at: "2026-06-26T09:30:00Z",
      document: {
        calibrationspec: "1.0",
        metadata: { id: "uniform", name: "Uniform" },
        printer: { identifier: "Printer-B" },
        transform: { scale: { uniform: 1 } },
        enabled: false,
      },
    };
    fetches(answer({ body: page([minimal, uniform]) }));
    const wrapper = await mounted();

    const rows = wrapper.findAll("tbody tr");
    const first = rows[0].findAll("td").map((cell) => cell.text());
    expect(first[3]).toBe("All jobs");
    expect(first[4]).toBe("—");
    expect(first[5]).toBe("—");
    expect(first[6]).toBe("—");
    expect(first[7]).toBe("page");
    expect(first[8]).toBe("Yes");
    expect(first[9]).toBe("2026-06-26T09:00:00Z");

    const second = rows[1].findAll("td").map((cell) => cell.text());
    expect(second[5]).toBe("uniform 1");
    expect(second[8]).toBe("No");
    expect(second[9]).toBe("2026-06-26T09:30:00Z");
  });

  it("says so when the server stores no calibration profile", async () => {
    fetches(answer({ body: page([]) }));
    const wrapper = await mounted();

    expect(wrapper.text()).toContain(
      "No calibration profiles yet. Start the calibration wizard to store one.",
    );
    expect(wrapper.find("table").exists()).toBe(false);
    expect(wrapper.find(".calibrations__pager").exists()).toBe(false);
  });

  it("reads one page at a time and says which page it shows", async () => {
    const fetch = fetches(
      answer({ body: page([calibration()], { count: 45, pages: 3 }) }),
      answer({
        body: page([calibration({ id: "second", document: { ...calibration().document, metadata: { id: "second", name: "Second" } } })], {
          index: 2,
          count: 45,
          pages: 3,
        }),
      }),
    );
    const wrapper = await mounted();
    const pagerButtons = () =>
      wrapper.findAll(".calibrations__pager button").map((candidate) => ({
        text: candidate.text(),
        disabled: candidate.attributes("disabled") !== undefined,
      }));

    expect(wrapper.text()).toContain("45 calibration profiles");
    expect(wrapper.text()).toContain("Page 1 of 3");
    expect(pagerButtons()).toEqual([
      { text: "Previous", disabled: true },
      { text: "Next", disabled: false },
    ]);

    await wrapper.findAll(".calibrations__pager button")[1].trigger("click");
    await flushPromises();

    expect(fetch.mock.calls[1][0]).toBe("/v1/calibrations?page=2");
    expect(wrapper.find("tbody tr").text()).toContain("Second");
    expect(wrapper.text()).toContain("Page 2 of 3");
    expect(pagerButtons()[0]).toEqual({ text: "Previous", disabled: false });
  });

  it("filters profiles by printer identifier through printer_id", async () => {
    const fetch = fetches(
      answer({ body: page([calibration()]) }),
      answer({ body: page([calibration()]) }),
      answer({ body: page([]) }),
    );
    const wrapper = await mounted();

    await wrapper.find("[name='calibration_printer_id']").setValue("OfficeLaser-Main");
    await wrapper.find(".calibrations__controls").trigger("submit");
    await flushPromises();

    expect(fetch.mock.calls[1][0]).toBe(
      "/v1/calibrations?page=1&printer_id=OfficeLaser-Main",
    );
    expect(fetch).toHaveBeenCalledTimes(2);

    await wrapper.find("[name='calibration_printer_id']").setValue("missing");
    await wrapper.find(".calibrations__controls").trigger("submit");
    await flushPromises();

    expect(fetch.mock.calls[2][0]).toBe("/v1/calibrations?page=1&printer_id=missing");
    expect(wrapper.text()).toContain("No calibration profile matches the printer missing.");
  });

  it("deletes a profile only after the question and reads the page again", async () => {
    const fetch = fetches(
      answer({ body: page([calibration()]) }),
      answer({ status: 204, body: null }),
      answer({ body: page([]) }),
    );
    const wrapper = await mounted();

    await button(wrapper, "Delete").trigger("click");
    expect(wrapper.find(".calibrations__confirm").text()).toContain(
      "Delete the calibration profile Laser sheet? There is no undo.",
    );
    expect(fetch).toHaveBeenCalledTimes(1);

    await button(wrapper, "Cancel").trigger("click");
    expect(wrapper.find(".calibrations__confirm").exists()).toBe(false);
    expect(wrapper.text()).toContain("Laser sheet");

    await button(wrapper, "Delete").trigger("click");
    await button(wrapper, "Delete it").trigger("click");
    await flushPromises();

    expect(fetch.mock.calls[1][0]).toBe("/v1/calibrations/laser-sheet");
    expect(fetch.mock.calls[1][1].method).toBe("DELETE");
    expect(fetch.mock.calls[2][0]).toBe("/v1/calibrations?page=1");
    expect(wrapper.find(".calibrations__done").text()).toBe(
      "Deleted the calibration profile Laser sheet with the id laser-sheet.",
    );
    expect(wrapper.text()).toContain(
      "No calibration profiles yet. Start the calibration wizard to store one.",
    );
  });

  it("shows the server's reason when a delete is refused", async () => {
    fetches(
      answer({ body: page([calibration()]) }),
      answer({
        status: 404,
        type: "application/problem+json",
        body: {
          type: "https://openlabelserver.org/errors/not-found",
          title: "Not Found",
          status: 404,
          detail: "The calibration profile was not found.",
        },
      }),
    );
    const wrapper = await mounted();

    await button(wrapper, "Delete").trigger("click");
    await button(wrapper, "Delete it").trigger("click");
    await flushPromises();

    expect(wrapper.find("[role='alert']").text()).toContain(
      "The calibration profile was not found.",
    );
    expect(wrapper.find("tbody tr").text()).toContain("Laser sheet");
    expect(wrapper.find(".calibrations__done").exists()).toBe(false);
  });

  it("changes name and enabled through PATCH with only the changed fields", async () => {
    const original = calibration();
    const changed = calibration({
      document: {
        ...original.document,
        metadata: { ...original.document.metadata, name: "Laser sheet v2" },
        enabled: false,
      },
    });
    const fetch = fetches(
      answer({ body: page([original]) }),
      answer({ body: changed }),
      answer({ body: page([changed]) }),
    );
    const wrapper = await mounted();

    await button(wrapper, "Change").trigger("click");
    expect(wrapper.find(".calibrations__change [name='change_name']").element.value).toBe(
      "Laser sheet",
    );
    expect(
      wrapper.find(".calibrations__change [name='change_description']").element.value,
    ).toBe("Laser correction.");
    expect(wrapper.find(".calibrations__change [name='change_enabled']").element.checked).toBe(
      true,
    );

    await wrapper.find(".calibrations__change [name='change_name']").setValue("Laser sheet v2");
    await wrapper.find(".calibrations__change [name='change_enabled']").setValue(false);
    await wrapper.find(".calibrations__change").trigger("submit");
    await flushPromises();

    expect(fetch.mock.calls[1][0]).toBe("/v1/calibrations/laser-sheet");
    expect(fetch.mock.calls[1][1].method).toBe("PATCH");
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({
      name: "Laser sheet v2",
      enabled: false,
    });
    expect(fetch.mock.calls[2][0]).toBe("/v1/calibrations?page=1");
    expect(wrapper.find(".calibrations__done").text()).toBe(
      "Changed the calibration profile Laser sheet v2 with the id laser-sheet.",
    );
    expect(wrapper.find(".calibrations__change").exists()).toBe(false);
  });

  it("sends nothing when a change edits no field and refuses an empty name", async () => {
    const fetch = fetches(answer({ body: page([calibration()]) }));
    const wrapper = await mounted();

    await button(wrapper, "Change").trigger("click");
    await wrapper.find(".calibrations__change").trigger("submit");
    await flushPromises();

    expect(wrapper.find(".calibrations__done").text()).toBe(
      "The calibration profile laser-sheet already states these values.",
    );
    expect(wrapper.find(".calibrations__change").exists()).toBe(false);
    expect(fetch).toHaveBeenCalledTimes(1);

    await button(wrapper, "Change").trigger("click");
    await wrapper.find(".calibrations__change [name='change_name']").setValue("  ");
    await wrapper.find(".calibrations__change").trigger("submit");
    await flushPromises();

    expect(wrapper.find(".calibrations__change-note").text()).toContain(
      "CalibrationSpec requires a name for every profile",
    );
    expect(wrapper.find(".calibrations__change").exists()).toBe(true);
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("stores a profile from the four-step wizard using the stored printer and stock", async () => {
    const expected = {
      calibrationspec: "1.0",
      metadata: {
        id: "wizard-profile",
        name: "Wizard profile",
        tags: ["office", "laser"],
        calibrated_by: "openlabelserver-calibration-wizard",
        calibration_method: "wizard",
      },
      printer: { identifier: "cups-a", model: "Zebra ZD421", connection: "cups" },
      target: { stock_id: "avery_5160", page_format: "letter" },
      transform: {
        offset: { x: -1.2, y: 0.4 },
        scale: { uniform: 1.01 },
        rotation: { angle: -0.5, origin: { x: 100, y: 50 } },
      },
      scope: "label",
      enabled: true,
    };
    const stored = {
      id: "wizard-profile",
      object: "calibration",
      created_at: "2026-06-26T11:00:00Z",
      updated_at: "2026-06-26T11:00:00Z",
      document: expected,
    };
    const fetch = fetches(
      answer({ body: page([]) }),
      answer({ body: page([printer()]) }),
      answer({ body: page([stock()]) }),
      answer({ status: 201, body: stored }),
      answer({ body: page([stored]) }),
    );
    const wrapper = await mounted();

    await button(wrapper, "Start the calibration wizard").trigger("click");
    await flushPromises();

    expect(fetch.mock.calls[1][0]).toBe("/v1/printers?page=1");
    expect(fetch.mock.calls[2][0]).toBe("/v1/stocks?page=1");
    expect(wrapper.find(".calibrations__wizard h2").text()).toBe("New calibration profile");
    expect(wrapper.find(".calibrations__step").text()).toBe(
      "Step 1 of 4 — Printer and target",
    );

    await wrapper
      .find(".calibrations__wizard [name='calibration_printer_choice']")
      .setValue("cups-a");
    expect(wrapper.find("[name='printer_identifier']").element.value).toBe("cups-a");
    expect(wrapper.find("[name='printer_model']").element.value).toBe("Zebra ZD421");
    expect(wrapper.find("[name='printer_connection']").element.value).toBe("cups");

    await wrapper
      .find(".calibrations__wizard [name='calibration_stock_choice']")
      .setValue("avery_5160");
    expect(wrapper.find("[name='target_stock_id']").element.value).toBe("avery_5160");
    expect(wrapper.find("[name='target_page_format']").element.value).toBe("letter");

    await advance(wrapper);
    expect(wrapper.find(".calibrations__step").text()).toBe(
      "Step 2 of 4 — Correction transform",
    );
    await fill(wrapper, {
      scope: "label",
      offset_x: "-1.2",
      offset_y: "0.4",
      scale_mode: "uniform",
      scale_uniform: "1.01",
      rotation_angle: "-0.5",
      origin_x: "100",
      origin_y: "50",
    });

    await advance(wrapper);
    expect(wrapper.find(".calibrations__step").text()).toBe("Step 3 of 4 — Profile details");
    await fill(wrapper, {
      calibration_id: "wizard-profile",
      calibration_name: "Wizard profile",
      calibration_tags: " office, laser ",
    });

    expect(wrapper.find("[name='calibration_calibrated_by']").element.value).toBe(
      "openlabelserver-calibration-wizard",
    );
    expect(wrapper.find("[name='calibration_method']").element.value).toBe("wizard");

    await advance(wrapper);
    expect(wrapper.find(".calibrations__step").text()).toBe("Step 4 of 4 — Review");
    expect(wrapper.find(".calibrations__preview").text()).toContain('"calibrationspec": "1.0"');
    expect(wrapper.find(".calibrations__preview").text()).toContain('"identifier": "cups-a"');
    expect(wrapper.find(".calibrations__warnings").exists()).toBe(false);

    await advance(wrapper);

    expect(fetch.mock.calls[3][0]).toBe("/v1/calibrations");
    expect(fetch.mock.calls[3][1].method).toBe("POST");
    expect(JSON.parse(fetch.mock.calls[3][1].body)).toEqual(expected);
    expect(fetch.mock.calls[4][0]).toBe("/v1/calibrations?page=1");
    expect(wrapper.find(".calibrations__done").text()).toBe(
      "Stored the calibration profile Wizard profile with the id wizard-profile.",
    );
    expect(wrapper.find(".calibrations__wizard").exists()).toBe(false);
    expect(wrapper.find("tbody tr").text()).toContain("Wizard profile");
  });

  it("refuses an invalid printer, scale and profile before sending anything", async () => {
    const fetch = fetches(
      answer({ body: page([]) }),
      answer({ body: page([printer()]) }),
      answer({ body: page([]) }),
    );
    const wrapper = await mounted();

    await button(wrapper, "Start the calibration wizard").trigger("click");
    await flushPromises();

    await fill(wrapper, { printer_identifier: "bad id!" });
    await advance(wrapper);

    expect(wrapper.find(".calibrations__note").text()).toContain("printer identifier");
    expect(wrapper.find(".calibrations__step").text()).toContain("Step 1 of 4");
    expect(fetch).toHaveBeenCalledTimes(3);

    await fill(wrapper, { printer_identifier: "cups-a" });
    await advance(wrapper);
    expect(wrapper.find(".calibrations__step").text()).toContain("Step 2 of 4");

    await fill(wrapper, { scale_mode: "separate", scale_x: "0", scale_y: "1" });
    await advance(wrapper);
    expect(wrapper.find(".calibrations__note").text()).toContain("horizontal scale");
    expect(wrapper.find(".calibrations__note").text()).toContain("above 0 (§6.4.2)");
    expect(wrapper.find(".calibrations__step").text()).toContain("Step 2 of 4");

    await fill(wrapper, { scale_x: "1" });
    await advance(wrapper);
    expect(wrapper.find(".calibrations__step").text()).toContain("Step 3 of 4");

    await advance(wrapper);
    expect(wrapper.find(".calibrations__note").text()).toContain(
      "CalibrationSpec requires an id of letters, numbers, underscores and hyphens",
    );
    expect(wrapper.find(".calibrations__step").text()).toContain("Step 3 of 4");

    await fill(wrapper, { calibration_id: "profile-one" });
    await advance(wrapper);
    expect(wrapper.find(".calibrations__note").text()).toContain(
      "CalibrationSpec requires a name for every profile",
    );
    expect(wrapper.find(".calibrations__step").text()).toContain("Step 3 of 4");

    await fill(wrapper, { calibration_name: "Profile one" });
    await advance(wrapper);
    expect(wrapper.find(".calibrations__step").text()).toContain("Step 4 of 4");
    expect(fetch).toHaveBeenCalledTimes(3);
  });

  it("shows the recommended-range warnings on review and still stores the profile", async () => {
    const expected = {
      calibrationspec: "1.0",
      metadata: {
        id: "warn-profile",
        name: "Warn profile",
        calibrated_by: "openlabelserver-calibration-wizard",
        calibration_method: "wizard",
      },
      printer: { identifier: "Printer-A" },
      transform: {
        offset: { x: 60, y: 0 },
        scale: { uniform: 1.1 },
        rotation: { angle: 6 },
      },
      scope: "page",
      enabled: true,
    };
    const stored = {
      id: "warn-profile",
      object: "calibration",
      created_at: "2026-06-26T11:00:00Z",
      updated_at: "2026-06-26T11:00:00Z",
      document: expected,
    };
    const fetch = fetches(
      answer({ body: page([]) }),
      answer({ body: page([]) }),
      answer({ body: page([]) }),
      answer({ status: 201, body: stored }),
      answer({ body: page([stored]) }),
    );
    const wrapper = await mounted();

    await button(wrapper, "Start the calibration wizard").trigger("click");
    await flushPromises();
    await fill(wrapper, { printer_identifier: "Printer-A" });
    await advance(wrapper);
    await fill(wrapper, {
      offset_x: "60",
      scale_mode: "uniform",
      scale_uniform: "1.1",
      rotation_angle: "6",
    });
    await advance(wrapper);
    await fill(wrapper, { calibration_id: "warn-profile", calibration_name: "Warn profile" });
    await advance(wrapper);

    expect(wrapper.find(".calibrations__warnings").text()).toContain(
      "Recommended ranges (§9.6)",
    );
    expect(wrapper.find(".calibrations__warnings").text()).toContain("Offset x (60 mm)");
    expect(wrapper.find(".calibrations__warnings").text()).toContain("Uniform scale (1.1)");
    expect(wrapper.find(".calibrations__warnings").text()).toContain("Rotation angle (6°)");

    await advance(wrapper);

    expect(fetch.mock.calls[3][0]).toBe("/v1/calibrations");
    expect(fetch.mock.calls[3][1].method).toBe("POST");
    expect(JSON.parse(fetch.mock.calls[3][1].body)).toEqual(expected);
  });

  it("replaces a profile through PUT keeping its id and metadata timestamps", async () => {
    const original = calibration();
    const replacement = {
      ...original.document,
      transform: {
        ...original.document.transform,
        offset: { x: 0.8, y: -0.3 },
      },
      enabled: false,
    };
    const expected = {
      ...replacement,
      metadata: {
        ...replacement.metadata,
        id: "laser-sheet",
      },
    };
    const replaced = { ...original, document: expected };
    const fetch = fetches(
      answer({ body: page([original]) }),
      answer({ body: page([]) }),
      answer({ body: page([]) }),
      answer({ body: replaced }),
      answer({ body: page([replaced]) }),
    );
    const wrapper = await mounted();

    await button(wrapper, "Replace").trigger("click");
    await flushPromises();

    expect(wrapper.find(".calibrations__wizard h2").text()).toBe(
      "Replace the calibration profile laser-sheet",
    );
    expect(wrapper.find("[name='printer_identifier']").element.value).toBe("OfficeLaser-Main");
    expect(wrapper.find("[name='printer_make']").element.value).toBe("HP");
    expect(wrapper.find("[name='printer_model']").element.value).toBe(
      "LaserJet Pro M404dn",
    );
    expect(wrapper.find("[name='printer_connection']").element.value).toBe("network");
    expect(wrapper.find("[name='printer_driver']").element.value).toBe("hplip");
    expect(wrapper.find("[name='target_stock_id']").element.value).toBe("avery_5160");
    expect(wrapper.find("[name='target_page_format']").element.value).toBe("letter");
    expect(wrapper.find("[name='target_media_type']").element.value).toBe("laser-sheet");

    await advance(wrapper);
    expect(wrapper.find("[name='offset_x']").element.value).toBe("0.5");
    expect(wrapper.find("[name='offset_y']").element.value).toBe("-0.3");
    expect(wrapper.find("[name='scale_mode']").element.value).toBe("separate");
    expect(wrapper.find("[name='scale_x']").element.value).toBe("1.002");
    expect(wrapper.find("[name='scale_y']").element.value).toBe("0.998");
    expect(wrapper.find("[name='rotation_angle']").element.value).toBe("-0.35");
    expect(wrapper.find("[name='origin_x']").element.value).toBe("107.95");
    expect(wrapper.find("[name='origin_y']").element.value).toBe("139.7");
    await fill(wrapper, { offset_x: "0.8" });

    await advance(wrapper);
    expect(wrapper.find("[name='calibration_id']").exists()).toBe(false);
    expect(wrapper.find(".calibrations__wizard strong").text()).toBe("laser-sheet");
    expect(wrapper.find("[name='calibration_name']").element.value).toBe("Laser sheet");
    expect(wrapper.find("[name='calibration_description']").element.value).toBe(
      "Laser correction.",
    );
    expect(wrapper.find("[name='calibration_tags']").element.value).toBe("laser, sheet");
    expect(wrapper.find("[name='calibration_method']").element.value).toBe("wizard");
    await fill(wrapper, { calibration_enabled: false });

    await advance(wrapper);
    expect(wrapper.find(".calibrations__step").text()).toBe("Step 4 of 4 — Review");
    expect(wrapper.find(".calibrations__preview").text()).toContain(
      '"created_at": "2026-06-26T10:00:00Z"',
    );
    expect(wrapper.find(".calibrations__preview").text()).toContain(
      '"updated_at": "2026-06-26T10:05:00Z"',
    );

    await advance(wrapper);

    expect(fetch.mock.calls[3][0]).toBe("/v1/calibrations/laser-sheet");
    expect(fetch.mock.calls[3][1].method).toBe("PUT");
    expect(JSON.parse(fetch.mock.calls[3][1].body)).toEqual(expected);
    expect(JSON.parse(fetch.mock.calls[3][1].body).metadata.id).toBe("laser-sheet");
    expect(JSON.parse(fetch.mock.calls[3][1].body).metadata.created_at).toBe(
      "2026-06-26T10:00:00Z",
    );
    expect(JSON.parse(fetch.mock.calls[3][1].body).metadata.updated_at).toBe(
      "2026-06-26T10:05:00Z",
    );
    expect(fetch.mock.calls[4][0]).toBe("/v1/calibrations?page=1");
    expect(wrapper.find(".calibrations__done").text()).toBe(
      "Replaced the calibration profile Laser sheet with the id laser-sheet.",
    );
  });

  it("shows the server's reason when a change is refused and keeps the form values", async () => {
    fetches(
      answer({ body: page([calibration()]) }),
      answer({
        status: 422,
        type: "application/problem+json",
        body: {
          type: "https://openlabelserver.org/errors/validation-error",
          title: "Validation Error",
          status: 422,
          detail: "CalibrationSpec document failed schema validation.",
          errors: [{ field: "metadata.name", code: "required", message: "must be a name" }],
        },
      }),
    );
    const wrapper = await mounted();

    await button(wrapper, "Change").trigger("click");
    await wrapper.find(".calibrations__change [name='change_name']").setValue("Taken name");
    await wrapper.find(".calibrations__change").trigger("submit");
    await flushPromises();

    expect(wrapper.find(".calibrations__problem").text()).toContain(
      "CalibrationSpec document failed schema validation.",
    );
    expect(wrapper.find(".calibrations__problem").text()).toContain("metadata.name");
    expect(wrapper.find(".calibrations__change").exists()).toBe(true);
    expect(wrapper.find(".calibrations__change [name='change_name']").element.value).toBe(
      "Taken name",
    );
    expect(wrapper.find(".calibrations__done").exists()).toBe(false);
  });

  it("shows the server's reason when the list read fails and Refresh reads again", async () => {
    const fetch = fetches(
      answer({
        status: 503,
        type: "application/problem+json",
        body: {
          type: "https://openlabelserver.org/errors/service-unavailable",
          title: "Service Unavailable",
          status: 503,
          detail: "The calibration catalog is unavailable.",
        },
      }),
      answer({ body: page([calibration()]) }),
    );
    const wrapper = await mounted();

    expect(wrapper.find(".calibrations__problem").text()).toContain(
      "The calibration catalog is unavailable.",
    );
    expect(wrapper.find("table").exists()).toBe(false);

    await button(wrapper, "Refresh").trigger("click");
    await flushPromises();

    expect(fetch.mock.calls[1][0]).toBe("/v1/calibrations?page=1");
    expect(wrapper.find(".calibrations__problem").exists()).toBe(false);
    expect(wrapper.find("tbody tr").text()).toContain("Laser sheet");
  });

  it("keeps the wizard values and shows the server's reason when a store is refused", async () => {
    const fetch = fetches(
      answer({ body: page([]) }),
      answer({ body: page([]) }),
      answer({ body: page([]) }),
      answer({
        status: 422,
        type: "application/problem+json",
        body: {
          type: "https://openlabelserver.org/errors/validation-error",
          title: "Validation Error",
          status: 422,
          detail: "CalibrationSpec document failed schema validation.",
          errors: [{ field: "metadata.id", code: "pattern", message: 'must match "^[a-zA-Z0-9_-]+$"' }],
        },
      }),
    );
    const wrapper = await mounted();

    await button(wrapper, "Start the calibration wizard").trigger("click");
    await flushPromises();
    await fill(wrapper, { printer_identifier: "Printer-A" });
    await advance(wrapper);
    await advance(wrapper);
    await fill(wrapper, { calibration_id: "dup", calibration_name: "Dup profile" });
    await advance(wrapper);
    await advance(wrapper);

    expect(fetch.mock.calls[3][0]).toBe("/v1/calibrations");
    expect(fetch.mock.calls[3][1].method).toBe("POST");
    expect(fetch).toHaveBeenCalledTimes(4);
    expect(wrapper.find(".calibrations__problem").text()).toContain(
      "CalibrationSpec document failed schema validation.",
    );
    expect(wrapper.find(".calibrations__problem").text()).toContain("metadata.id");
    expect(wrapper.find(".calibrations__wizard").exists()).toBe(true);
    expect(wrapper.find(".calibrations__step").text()).toBe("Step 4 of 4 — Review");
    expect(wrapper.find(".calibrations__wizard [name='calibration_id']").exists()).toBe(false);
    expect(wrapper.find(".calibrations__preview").text()).toContain('"id": "dup"');
    expect(wrapper.find(".calibrations__done").exists()).toBe(false);
  });
});
