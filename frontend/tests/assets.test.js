import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { routes } from "../src/router/index.js";
import AssetsView from "../src/views/AssetsView.vue";

function page(assets, { index = 1, count = assets.length, pages = 1 } = {}) {
  return {
    object: "list",
    data: assets,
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

const DIGEST = "a".repeat(64);

// One Asset resource as API §8.6 and OpenAPI's Asset schema describe it.
function asset(overrides = {}) {
  return {
    id: "ast_abc123",
    object: "asset",
    name: "Brand logo",
    content_type: "image/png",
    size_bytes: 2048,
    sha256: DIGEST,
    url: "/v1/assets/ast_abc123/content",
    created_at: "2026-06-26T10:00:00Z",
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

/** One button of the only row on screen, found by the words on it. */
function rowButton(wrapper, text) {
  return wrapper.find("tbody tr").findAll("button").find((button) => button.text() === text);
}

/** Choose a file in the upload form, as the reader does. */
async function chooseAssetFile(wrapper, file) {
  const input = wrapper.find("input[name='asset_file']");
  Object.defineProperty(input.element, "files", { value: [file], configurable: true });
  await input.trigger("change");
}

/** Press Delete, then the Delete it that confirms it. */
async function deleteRow(wrapper) {
  await rowButton(wrapper, "Delete").trigger("click");
  await rowButton(wrapper, "Delete it").trigger("click");
  await flushPromises();
}

async function mounted() {
  const router = createRouter({ history: createMemoryHistory(), routes });
  await router.push("/assets");
  await router.isReady();
  const wrapper = mount(AssetsView, { global: { plugins: [router] } });
  await flushPromises();
  return wrapper;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the assets screen", () => {
  it("lists the assets a page holds with their metadata and a download link", async () => {
    const fetch = fetches(answer({ body: page([asset()]) }));
    const wrapper = await mounted();

    expect(fetch).toHaveBeenCalledTimes(1);
    expect(fetch.mock.calls[0][0]).toBe("/v1/assets?page=1");

    const row = wrapper.find("tbody tr");
    const cells = row.findAll("td").map((cell) => cell.text());
    expect(cells[0]).toBe("Brand logo");
    expect(cells[1]).toBe("ast_abc123");
    expect(cells[2]).toBe("image/png");
    expect(cells[3]).toBe("2048 bytes");
    expect(cells[4]).toBe(DIGEST);
    expect(cells[5]).toBe("2026-06-26T10:00:00Z");

    const link = row.find("td.assets__actions a");
    expect(link.text()).toBe("Download");
    expect(link.attributes("href")).toBe("/v1/assets/ast_abc123/content");
    expect(link.attributes("download")).toBe("Brand logo");
    expect(wrapper.text()).toContain("1 asset.");
  });

  it("downloads from this origin when the resource publishes an absolute url", async () => {
    // The backend answers `url` as an absolute URI naming the API's own host,
    // which behind the frontend server is the internal backend address; the
    // link the browser gets must stay on the app's origin through `/v1`.
    fetches(
      answer({
        body: page([asset({ url: "http://backend:8000/v1/assets/ast_abc123/content" })]),
      }),
    );
    const wrapper = await mounted();

    const link = wrapper.find("tbody tr td.assets__actions a");
    expect(link.attributes("href")).toBe("/v1/assets/ast_abc123/content");
    expect(link.attributes("href")).not.toContain("http");
  });

  it("says so when the server stores no asset", async () => {
    fetches(answer({ body: page([]) }));
    const wrapper = await mounted();

    expect(wrapper.text()).toContain("No assets yet. Upload a file to store one.");
    expect(wrapper.find("table").exists()).toBe(false);
  });

  it("reads one page at a time and says which page it shows", async () => {
    const fetch = fetches(
      answer({ body: page([asset({ id: "ast_a" })], { count: 45, pages: 3 }) }),
      answer({
        body: page([asset({ id: "ast_b" })], { index: 2, count: 45, pages: 3 }),
      }),
    );
    const wrapper = await mounted();
    const pager = () =>
      wrapper.findAll(".assets__pager button").map((button) => ({
        text: button.text(),
        disabled: button.attributes("disabled") !== undefined,
      }));

    expect(wrapper.text()).toContain("45 assets");
    expect(wrapper.text()).toContain("Page 1 of 3");
    expect(pager()).toEqual([
      { text: "Previous", disabled: true },
      { text: "Next", disabled: false },
    ]);

    await wrapper.findAll(".assets__pager button")[1].trigger("click");
    await flushPromises();

    expect(fetch.mock.calls[1][0]).toBe("/v1/assets?page=2");
    expect(wrapper.find("tbody tr").text()).toContain("ast_b");
    expect(wrapper.text()).toContain("Page 2 of 3");
  });

  it("filters by content type through the query parameter API §8.6 publishes", async () => {
    const fetch = fetches(
      answer({ body: page([asset()]) }),
      answer({ body: page([asset()], { count: 45, pages: 3 }) }),
      answer({ body: page([]) }),
      answer({ body: page([]) }),
    );
    const wrapper = await mounted();

    await wrapper.find("select[name='asset_content_type']").setValue("image/png");
    await wrapper.find(".assets__controls").trigger("submit");
    await flushPromises();

    expect(fetch.mock.calls[1][0]).toBe("/v1/assets?page=1&content_type=image%2Fpng");
    expect(wrapper.findAll("tbody tr")).toHaveLength(1);

    await wrapper.find("select[name='asset_content_type']").setValue("font/ttf");
    await wrapper.find(".assets__controls").trigger("submit");
    await flushPromises();

    expect(fetch.mock.calls[2][0]).toBe("/v1/assets?page=1&content_type=font%2Fttf");
    expect(wrapper.text()).toContain("No asset matches the content type font/ttf.");
    expect(wrapper.text()).not.toContain("No assets yet.");

    // Refresh reads again with the same content type, so the filter is not lost.
    await wrapper.findAll("button").find((button) => button.text() === "Refresh").trigger("click");
    await flushPromises();

    expect(fetch.mock.calls[3][0]).toBe("/v1/assets?page=1&content_type=font%2Fttf");
  });

  it("uploads a file as multipart, sends the optional fields, and reads the page again", async () => {
    const fetch = fetches(
      answer({ body: page([]) }),
      answer({ status: 201, body: asset() }),
      answer({ body: page([asset()]) }),
    );
    const wrapper = await mounted();

    // No file chosen: nothing is sent, and the form says what is missing.
    await wrapper.find(".assets__upload").trigger("submit");
    await flushPromises();
    expect(wrapper.find(".assets__upload-note").text()).toBe("Choose a file to upload.");
    expect(fetch).toHaveBeenCalledTimes(1);

    const file = new File(["png-bytes"], "logo.png", { type: "image/png" });
    await chooseAssetFile(wrapper, file);
    await wrapper.find("input[name='asset_name']").setValue(" Brand logo ");
    await wrapper.find("select[name='asset_upload_content_type']").setValue("image/png");
    await wrapper.find(".assets__upload").trigger("submit");
    await flushPromises();

    const [target, init] = fetch.mock.calls[1];
    expect(target).toBe("/v1/assets");
    expect(init.method).toBe("POST");
    expect(init.body).toBeInstanceOf(FormData);
    expect(init.body.get("file")).toBe(file);
    expect(init.body.get("name")).toBe("Brand logo");
    expect(init.body.get("content_type")).toBe("image/png");
    // The browser sets the multipart boundary, so the client adds no content type.
    expect(init.headers["content-type"]).toBeUndefined();

    expect(fetch.mock.calls[2][0]).toBe("/v1/assets?page=1");
    expect(wrapper.find(".assets__uploaded").text()).toContain(
      "Uploaded Brand logo as ast_abc123 (image/png, 2048 bytes).",
    );
    expect(wrapper.find("input[name='asset_name']").element.value).toBe("");
    expect(wrapper.find("tbody tr").text()).toContain("Brand logo");
  });

  it("omits the optional name and content type hint when they are empty", async () => {
    const fetch = fetches(
      answer({ body: page([]) }),
      answer({ status: 201, body: asset({ name: "logo.png" }) }),
      answer({ body: page([asset({ name: "logo.png" })]) }),
    );
    const wrapper = await mounted();

    const file = new File(["png-bytes"], "logo.png", { type: "image/png" });
    await chooseAssetFile(wrapper, file);
    await wrapper.find(".assets__upload").trigger("submit");
    await flushPromises();

    const body = fetch.mock.calls[1][1].body;
    expect(body.get("file")).toBe(file);
    expect(body.get("name")).toBeNull();
    expect(body.get("content_type")).toBeNull();
    expect(wrapper.find(".assets__uploaded").text()).toContain(
      "Uploaded logo.png as ast_abc123 (image/png, 2048 bytes).",
    );
  });

  it("shows the server's reason when it refuses an upload and keeps the form values", async () => {
    const fetch = fetches(
      answer({ body: page([]) }),
      answer({
        status: 422,
        type: "application/problem+json",
        body: {
          type: "https://openlabelserver.org/errors/validation-error",
          title: "Validation Error",
          status: 422,
          detail: 'The content type "text/plain" is not one API §8.6 allows.',
          errors: [
            {
              field: "file",
              message:
                "must be one of: application/octet-stream, font/otf, font/ttf, image/jpeg, image/png, image/svg+xml",
            },
          ],
        },
      }),
    );
    const wrapper = await mounted();

    const file = new File(["hello"], "notes.txt", { type: "text/plain" });
    await chooseAssetFile(wrapper, file);
    await wrapper.find("input[name='asset_name']").setValue("Notes");
    await wrapper.find(".assets__upload").trigger("submit");
    await flushPromises();

    const problem = wrapper.find(".assets__problem");
    expect(problem.text()).toContain(
      'The content type "text/plain" is not one API §8.6 allows.',
    );
    expect(problem.text()).toContain("file: must be one of:");
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(wrapper.find("input[name='asset_name']").element.value).toBe("Notes");
    expect(wrapper.find(".assets__uploaded").exists()).toBe(false);
  });

  it("asks before it deletes, and sends nothing until the writer confirms", async () => {
    const fetch = fetches(answer({ body: page([asset()]) }));
    const wrapper = await mounted();

    await rowButton(wrapper, "Delete").trigger("click");

    // The question names the asset, says there is no undo, and sends nothing.
    expect(wrapper.find(".assets__confirm").text()).toContain(
      "Delete the asset Brand logo? There is no undo.",
    );
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(rowButton(wrapper, "Delete")).toBeUndefined();
    expect(wrapper.find("td.assets__actions a").exists()).toBe(false);

    // Cancel closes the question and keeps the asset and its download link.
    await rowButton(wrapper, "Cancel").trigger("click");
    expect(wrapper.find(".assets__confirm").exists()).toBe(false);
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(wrapper.find("tbody tr").text()).toContain("Brand logo");
    expect(wrapper.find("td.assets__actions a").exists()).toBe(true);
  });

  it("deletes the asset a row names, and reads the page again", async () => {
    const fetch = fetches(
      answer({ body: page([asset()]) }),
      answer({ status: 204 }),
      answer({ body: page([]) }),
    );
    const wrapper = await mounted();

    await deleteRow(wrapper);

    expect(fetch.mock.calls[1][0]).toBe("/v1/assets/ast_abc123");
    expect(fetch.mock.calls[1][1].method).toBe("DELETE");
    // The table is read again, so it shows what the server holds.
    expect(fetch.mock.calls[2][0]).toBe("/v1/assets?page=1");
    expect(fetch.mock.calls[2][1].method).toBe("GET");
    expect(wrapper.find(".assets__done").text()).toContain(
      "Deleted the asset Brand logo with the id ast_abc123.",
    );
    expect(wrapper.find("tbody tr").exists()).toBe(false);
    expect(wrapper.text()).toContain("No assets yet.");
  });

  it("steps back a page when a delete empties it", async () => {
    const fetch = fetches(
      answer({ body: page([asset({ id: "ast_b" })], { index: 2, count: 21, pages: 3 }) }),
      answer({ status: 204 }),
      answer({ body: page([], { index: 2, count: 20, pages: 1 }) }),
      answer({ body: page([asset()], { count: 20, pages: 1 }) }),
    );
    const wrapper = await mounted();

    await deleteRow(wrapper);

    // The page the delete emptied no longer exists, so the screen reads the page
    // before it rather than leaving the writer on an empty page with no pager.
    expect(fetch.mock.calls[2][0]).toBe("/v1/assets?page=2");
    expect(fetch.mock.calls[3][0]).toBe("/v1/assets?page=1");
    expect(wrapper.find("tbody tr").text()).toContain("Brand logo");
  });

  it("shows the server's reason when it refuses the delete", async () => {
    const fetch = fetches(
      answer({ body: page([asset()]) }),
      answer({
        status: 404,
        type: "application/problem+json",
        body: {
          type: "https://openlabelserver.org/errors/not-found",
          title: "Not Found",
          status: 404,
          detail: "The asset ast_abc123 is not stored.",
        },
      }),
    );
    const wrapper = await mounted();

    await deleteRow(wrapper);

    expect(wrapper.find(".assets__problem").text()).toContain(
      "The asset ast_abc123 is not stored.",
    );
    expect(fetch).toHaveBeenCalledTimes(2);
    // A refusal leaves the row on screen with its reason above the table.
    expect(wrapper.find("tbody tr").text()).toContain("Brand logo");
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
          detail: "The asset store is not reachable.",
        },
      }),
      answer({ body: page([asset()]) }),
    );
    const wrapper = await mounted();

    expect(wrapper.find("[role='alert']").text()).toContain(
      "The asset store is not reachable.",
    );

    await wrapper.findAll("button").find((button) => button.text() === "Refresh").trigger("click");
    await flushPromises();

    expect(fetch).toHaveBeenCalledTimes(2);
    expect(wrapper.find("[role='alert']").exists()).toBe(false);
    expect(wrapper.find("tbody tr").text()).toContain("Brand logo");
  });
});
