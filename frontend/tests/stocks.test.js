import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { routes } from "../src/router/index.js";
import StocksView from "../src/views/StocksView.vue";

function page(stocks, { index = 1, count = stocks.length, pages = 1 } = {}) {
  return {
    object: "list",
    data: stocks,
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

// The published Avery 5160 stock (StockSpec §8), as the stocks resource carries it.
function stock(overrides = {}) {
  return {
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

// The values a complete stock needs (StockSpec §4), keyed by the form's own names.
const AVERY_FIELDS = {
  stock_id: "avery_5160",
  stock_name: "Avery 5160",
  page_width: "216",
  page_height: "279",
  stock_width: "66.7",
  stock_height: "25.4",
  stock_rows: "10",
  stock_columns: "3",
  stock_margin_left: "4.8",
  stock_margin_top: "12.7",
  stock_horizontal_pitch: "69.9",
  stock_vertical_pitch: "25.4",
};

/** The Change button of the only row on screen. */
function changeButton(wrapper) {
  return wrapper
    .find("tbody tr")
    .findAll("button")
    .find((button) => button.text() === "Change");
}

/** One button of the only row on screen, found by the words on it. */
function rowButton(wrapper, text) {
  return wrapper.find("tbody tr").findAll("button").find((button) => button.text() === text);
}

/** The row's Delete button, which asks the question rather than sending anything. */
function deleteButton(wrapper) {
  return rowButton(wrapper, "Delete");
}

/** Press Delete, then the Delete it that confirms it. */
async function deleteRow(wrapper) {
  await deleteButton(wrapper).trigger("click");
  await rowButton(wrapper, "Delete it").trigger("click");
}

/** Fill the create form and store the stock, as the reader does. */
async function store(wrapper, fields) {
  for (const [name, value] of Object.entries(fields)) {
    await wrapper.find(`input[name='${name}']`).setValue(value);
  }
  await wrapper.find(".stocks__create").trigger("submit");
  await flushPromises();
}

async function mounted() {
  const router = createRouter({ history: createMemoryHistory(), routes });
  await router.push("/stocks");
  await router.isReady();
  const wrapper = mount(StocksView, { global: { plugins: [router] } });
  await flushPromises();
  return wrapper;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the stocks screen", () => {
  it("lists the stocks a page holds with their label, grid and margins", async () => {
    const fetch = fetches(answer({ body: page([stock()]) }));
    const wrapper = await mounted();

    expect(fetch).toHaveBeenCalledTimes(1);
    expect(fetch.mock.calls[0][0]).toBe("/v1/stocks?page=1");

    const row = wrapper.find("tbody tr");
    const cells = row.findAll("td").map((cell) => cell.text());
    expect(cells[0]).toBe("Avery 5160");
    expect(cells[1]).toBe("avery_5160");
    // StockSpec §5.3, §5.4 and §5.5 state the label, the grid and the margins.
    expect(cells[2]).toBe("66.7 × 25.4 mm");
    expect(cells[3]).toBe("10 × 3");
    expect(cells[4]).toBe("left 4.8 mm, top 12.7 mm");

    const link = row.find("a");
    expect(link.text()).toBe("Open");
    expect(link.attributes("href")).toBe("/editor?stock=avery_5160");
    expect(wrapper.text()).toContain("1 stock.");
  });

  it("says so when the server stores no stock", async () => {
    fetches(answer({ body: page([]) }));
    const wrapper = await mounted();

    expect(wrapper.text()).toContain("No stocks yet. The server stores no StockSpec document.");
    expect(wrapper.find("table").exists()).toBe(false);
  });

  it("reads one page at a time and says which page it shows", async () => {
    const fetch = fetches(
      answer({ body: page([stock({ id: "a" })], { count: 45, pages: 3 }) }),
      answer({ body: page([stock({ id: "b" })], { index: 2, count: 45, pages: 3 }) }),
    );
    const wrapper = await mounted();
    const pager = () =>
      wrapper.findAll(".stocks__pager button").map((button) => ({
        text: button.text(),
        disabled: button.attributes("disabled") !== undefined,
      }));

    expect(wrapper.text()).toContain("45 stocks");
    expect(wrapper.text()).toContain("Page 1 of 3");
    expect(pager()).toEqual([
      { text: "Previous", disabled: true },
      { text: "Next", disabled: false },
    ]);

    await wrapper.findAll(".stocks__pager button")[1].trigger("click");
    await flushPromises();

    expect(fetch.mock.calls[1][0]).toBe("/v1/stocks?page=2");
    expect(wrapper.find("tbody tr").text()).toContain("b");
    expect(wrapper.text()).toContain("Page 2 of 3");
  });

  it("finds a stock by name through the filter the API publishes", async () => {
    const fetch = fetches(
      answer({ body: page([stock()]) }),
      answer({ body: page([stock()]) }),
      answer({ body: page([]) }),
      answer({ body: page([]) }),
    );
    const wrapper = await mounted();

    await wrapper.find("input[name='stock_filter']").setValue(" avery ");
    await wrapper.find(".stocks__controls").trigger("submit");
    await flushPromises();

    // API §6.1 publishes `filter`, and §8.4 matches it against metadata.name; a
    // search starts at page one.
    expect(fetch.mock.calls[1][0]).toBe("/v1/stocks?page=1&filter=avery");
    expect(wrapper.findAll("tbody tr")).toHaveLength(1);

    await wrapper.find("input[name='stock_filter']").setValue("nothing");
    await wrapper.find(".stocks__controls").trigger("submit");
    await flushPromises();

    expect(fetch.mock.calls[2][0]).toBe("/v1/stocks?page=1&filter=nothing");
    expect(wrapper.text()).toContain("No stock matches the name nothing.");
    expect(wrapper.text()).not.toContain("No stocks yet.");

    // Refresh reads again with the same text, so the search is not lost.
    await wrapper.findAll("button").find((button) => button.text() === "Refresh").trigger("click");
    await flushPromises();

    expect(fetch.mock.calls[3][0]).toBe("/v1/stocks?page=1&filter=nothing");
  });

  it("asks before it deletes, and sends nothing until the writer confirms", async () => {
    const fetch = fetches(answer({ body: page([stock()]) }));
    const wrapper = await mounted();

    await deleteButton(wrapper).trigger("click");

    // The question names the stock, says there is no undo, and sends nothing.
    expect(wrapper.find(".stocks__confirm").text()).toContain(
      "Delete the stock Avery 5160? There is no undo.",
    );
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(rowButton(wrapper, "Delete")).toBeUndefined();

    // Cancel closes the question and keeps the stock.
    await rowButton(wrapper, "Cancel").trigger("click");
    expect(wrapper.find(".stocks__confirm").exists()).toBe(false);
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(wrapper.find("tbody tr").text()).toContain("Avery 5160");

    // Delete asks again, and still sends nothing on its own.
    await deleteButton(wrapper).trigger("click");
    expect(wrapper.find(".stocks__confirm").exists()).toBe(true);
    // The question takes the cell's place, so the row offers no second task.
    expect(rowButton(wrapper, "Change")).toBeUndefined();
    expect(fetch).toHaveBeenCalledTimes(1);

    // A pending question closes the change form, so the screen never holds two
    // unconfirmed tasks at once.
    await rowButton(wrapper, "Cancel").trigger("click");
    await changeButton(wrapper).trigger("click");
    expect(wrapper.find("form.stocks__change").exists()).toBe(true);
    await deleteButton(wrapper).trigger("click");
    expect(wrapper.find("form.stocks__change").exists()).toBe(false);
    expect(wrapper.find(".stocks__confirm").exists()).toBe(true);
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("deletes the stock a row names, and reads the page again", async () => {
    const fetch = fetches(
      answer({ body: page([stock()]) }),
      answer({ status: 204 }),
      answer({ body: page([]) }),
    );
    const wrapper = await mounted();

    await deleteRow(wrapper);
    await flushPromises();

    expect(fetch.mock.calls[1][0]).toBe("/v1/stocks/avery_5160");
    expect(fetch.mock.calls[1][1].method).toBe("DELETE");
    // The table is read again, so it shows what the server holds.
    expect(fetch.mock.calls[2][0]).toBe("/v1/stocks?page=1");
    expect(fetch.mock.calls[2][1].method).toBe("GET");
    expect(wrapper.find(".stocks__done").text()).toContain(
      "Deleted the stock Avery 5160 with the id avery_5160.",
    );
    expect(wrapper.find("tbody tr").exists()).toBe(false);
    expect(wrapper.text()).toContain("No stocks yet.");
  });

  it("steps back a page when a delete empties it", async () => {
    const fetch = fetches(
      answer({ body: page([stock({ id: "b" })], { index: 2, count: 21, pages: 3 }) }),
      answer({ status: 204 }),
      answer({ body: page([], { index: 2, count: 20, pages: 1 }) }),
      answer({ body: page([stock()], { count: 20, pages: 1 }) }),
    );
    const wrapper = await mounted();

    await deleteRow(wrapper);
    await flushPromises();

    // The page the delete emptied no longer exists, so the screen reads the page
    // before it rather than leaving the writer on an empty page with no pager.
    expect(fetch.mock.calls[2][0]).toBe("/v1/stocks?page=2");
    expect(fetch.mock.calls[3][0]).toBe("/v1/stocks?page=1");
    expect(wrapper.find("tbody tr").text()).toContain("Avery 5160");
  });

  it("shows the server's reason when it refuses the delete", async () => {
    const fetch = fetches(
      answer({ body: page([stock()]) }),
      answer({
        status: 404,
        body: {
          title: "Not Found",
          status: 404,
          detail: "No stock is stored with the id avery_5160.",
        },
      }),
    );
    const wrapper = await mounted();

    await deleteRow(wrapper);
    await flushPromises();

    expect(wrapper.find("[role='alert']").text()).toContain(
      "No stock is stored with the id avery_5160.",
    );
    // The row stays, because the server answered `404` rather than `204`.
    expect(wrapper.find("tbody tr").text()).toContain("Avery 5160");
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it("changes the name and description a stock states, and reads the page again", async () => {
    const fetch = fetches(
      answer({ body: page([stock()]) }),
      answer({
        body: stock({
          document: {
            ...stock().document,
            metadata: {
              id: "avery_5160",
              name: "Avery 5160 (30-up)",
              description: "30-up letter sheet",
            },
          },
        }),
      }),
      answer({ body: page([stock()]) }),
    );
    const wrapper = await mounted();

    await changeButton(wrapper).trigger("click");
    // The form holds what the stock states, so the writer keeps or writes a value.
    expect(wrapper.find("input[name='change_name']").element.value).toBe("Avery 5160");
    expect(wrapper.find("input[name='change_description']").element.value).toBe("");

    await wrapper.find("input[name='change_name']").setValue("Avery 5160 (30-up)");
    await wrapper.find("input[name='change_description']").setValue("30-up letter sheet");
    await wrapper.find("form.stocks__change").trigger("submit");
    await flushPromises();

    expect(fetch.mock.calls[1][0]).toBe("/v1/stocks/avery_5160");
    expect(fetch.mock.calls[1][1].method).toBe("PATCH");
    // API §8.4's `StockPatch`: the metadata the form states, and nothing else.
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({
      name: "Avery 5160 (30-up)",
      description: "30-up letter sheet",
    });
    // A new name moves the row in a catalog the server sorts by name, so the page
    // is read again.
    expect(fetch.mock.calls[2][0]).toBe("/v1/stocks?page=1");
    expect(wrapper.find(".stocks__done").text()).toContain(
      "Changed the stock Avery 5160 (30-up) with the id avery_5160.",
    );
    expect(wrapper.find("form.stocks__change").exists()).toBe(false);
  });

  it("refuses a change with no name, and sends nothing", async () => {
    const fetch = fetches(answer({ body: page([stock()]) }));
    const wrapper = await mounted();

    await changeButton(wrapper).trigger("click");
    await wrapper.find("input[name='change_name']").setValue("  ");
    await wrapper.find("form.stocks__change").trigger("submit");
    await flushPromises();

    expect(wrapper.find(".stocks__change-note").text()).toContain(
      "StockSpec requires a name for every stock (§5.1).",
    );
    expect(fetch).toHaveBeenCalledTimes(1);
    // The form stays, so the writer can write the name that is missing.
    expect(wrapper.find("form.stocks__change").exists()).toBe(true);
  });

  it("shows the server's reason when it refuses the change", async () => {
    fetches(
      answer({ body: page([stock()]) }),
      answer({
        status: 404,
        body: {
          title: "Not Found",
          status: 404,
          detail: "No stock is stored with the id avery_5160.",
        },
      }),
    );
    const wrapper = await mounted();

    await changeButton(wrapper).trigger("click");
    await wrapper.find("input[name='change_name']").setValue("Avery 5160 v2");
    await wrapper.find("form.stocks__change").trigger("submit");
    await flushPromises();

    expect(wrapper.find("[role='alert']").text()).toContain(
      "No stock is stored with the id avery_5160.",
    );
    // The form keeps what the writer typed, to send it again.
    expect(wrapper.find("input[name='change_name']").element.value).toBe("Avery 5160 v2");
    expect(wrapper.find(".stocks__done").exists()).toBe(false);
  });

  it("sends only the field the writer changed, and nothing when neither changed", async () => {
    const described = stock({
      document: {
        ...stock().document,
        metadata: {
          id: "avery_5160",
          name: "Avery 5160",
          description: "30-up letter sheet",
        },
      },
    });
    const fetch = fetches(
      answer({ body: page([described]) }),
      answer({ body: described }),
      answer({ body: page([described]) }),
    );
    const wrapper = await mounted();

    // Save with the values the stock already states: nothing to send.
    await changeButton(wrapper).trigger("click");
    await wrapper.find("form.stocks__change").trigger("submit");
    await flushPromises();

    expect(fetch).toHaveBeenCalledTimes(1);
    expect(wrapper.find(".stocks__done").text()).toContain(
      "The stock avery_5160 already states these values.",
    );
    expect(wrapper.find("form.stocks__change").exists()).toBe(false);

    // A new name alone: the unchanged description stays out of the patch.
    await changeButton(wrapper).trigger("click");
    await wrapper.find("input[name='change_name']").setValue("Avery 5160 v2");
    await wrapper.find("form.stocks__change").trigger("submit");
    await flushPromises();

    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ name: "Avery 5160 v2" });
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
          detail: "The stock catalog is not reachable.",
        },
      }),
      answer({ body: page([stock()]) }),
    );
    const wrapper = await mounted();

    expect(wrapper.find("[role='alert']").text()).toContain(
      "The stock catalog is not reachable.",
    );

    await wrapper.findAll("button").find((button) => button.text() === "Refresh").trigger("click");
    await flushPromises();

    expect(fetch).toHaveBeenCalledTimes(2);
    expect(wrapper.find("[role='alert']").exists()).toBe(false);
    expect(wrapper.find("tbody tr").text()).toContain("Avery 5160");
  });

  it("stores the stock the form states, and reads the catalog again", async () => {
    const fetch = fetches(
      answer({ body: page([]) }),
      answer({ status: 201, body: stock() }),
      answer({ body: page([stock()]) }),
    );
    const wrapper = await mounted();

    await store(wrapper, AVERY_FIELDS);

    expect(fetch.mock.calls[1][0]).toBe("/v1/stocks");
    expect(fetch.mock.calls[1][1].method).toBe("POST");
    // StockSpec §4: the sections every document requires, and §9.3's id.
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({
      stockspec: "1.0",
      metadata: { id: "avery_5160", name: "Avery 5160" },
      page: { width: 216, height: 279 },
      label: { width: 66.7, height: 25.4 },
      grid: { rows: 10, columns: 3 },
      margins: { left: 4.8, top: 12.7 },
      pitch: { horizontal: 69.9, vertical: 25.4 },
    });

    expect(fetch.mock.calls[2][0]).toBe("/v1/stocks?page=1");
    expect(wrapper.find(".stocks__stored").text()).toContain(
      "Stored the stock Avery 5160 with the id avery_5160.",
    );
    expect(wrapper.find("tbody tr").text()).toContain("Avery 5160");
    // The form is empty again, ready for the next stock.
    expect(wrapper.find("input[name='stock_id']").element.value).toBe("");
  });

  it("stores a stock with the description the form states", async () => {
    const fetch = fetches(
      answer({ body: page([]) }),
      answer({ status: 201, body: stock() }),
      answer({ body: page([stock()]) }),
    );
    const wrapper = await mounted();

    await store(wrapper, { ...AVERY_FIELDS, stock_description: "30-up letter sheet" });

    // StockSpec §5.1: the optional description travels in the metadata.
    expect(JSON.parse(fetch.mock.calls[1][1].body).metadata).toEqual({
      id: "avery_5160",
      name: "Avery 5160",
      description: "30-up letter sheet",
    });
    // The form is empty again, so the next stock does not inherit the description.
    expect(wrapper.find("input[name='stock_description']").element.value).toBe("");
  });

  it("refuses an id and a value StockSpec would reject, and sends nothing", async () => {
    const fetch = fetches(answer({ body: page([]) }));
    const wrapper = await mounted();

    // StockSpec §5.1: the id is a slug.
    await store(wrapper, { ...AVERY_FIELDS, stock_id: "avery 5160" });
    expect(wrapper.find(".stocks__create-note").text()).toContain(
      "StockSpec requires an id of letters, numbers, underscores and hyphens",
    );

    // §5.4 and §6.1: the grid holds at least one whole row.
    await store(wrapper, { ...AVERY_FIELDS, stock_rows: "0" });
    expect(wrapper.find(".stocks__create-note").text()).toContain(
      "The row count must be a whole number of one or more.",
    );

    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("shows the reason the server refused the stock", async () => {
    fetches(
      answer({ body: page([]) }),
      answer({
        status: 409,
        body: {
          title: "Conflict",
          status: 409,
          detail: "A stock with the id avery_5160 is already stored.",
        },
      }),
    );
    const wrapper = await mounted();

    await store(wrapper, AVERY_FIELDS);

    expect(wrapper.find("[role='alert']").text()).toContain(
      "A stock with the id avery_5160 is already stored.",
    );
    expect(wrapper.find(".stocks__stored").exists()).toBe(false);
  });

  it("shows a stock whose document states no geometry without guessing it", async () => {
    fetches(
      answer({
        body: page([
          stock({
            document: {
              stockspec: "1.0",
              metadata: { id: "avery_5160", name: "Avery 5160" },
            },
          }),
        ]),
      }),
    );
    const wrapper = await mounted();

    const cells = wrapper.find("tbody tr").findAll("td").map((cell) => cell.text());
    expect(cells[2]).toBe("—");
    expect(cells[3]).toBe("—");
    expect(cells[4]).toBe("—");
  });
});
