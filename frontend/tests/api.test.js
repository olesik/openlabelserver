import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ApiProblem,
  BASE_PATH,
  PROBLEM_MEDIA_TYPE,
  request,
  requestFile,
  url,
} from "../src/api/client.js";
import config from "../vite.config.js";

const { server } = config;

function answer({ status = 200, statusText = "", body = null, type = "application/json" } = {}) {
  const text = body === null ? "" : JSON.stringify(body);
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText,
    headers: {
      get: (name) => (text && name.toLowerCase() === "content-type" ? type : null),
    },
    text: async () => text,
  };
}

function fakeFetch(response) {
  const fetch = vi.fn().mockResolvedValue(response);
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the API client", () => {
  it("proxies the prefix it speaks", () => {
    expect(server.proxy[BASE_PATH]).toBeDefined();
    expect(server.proxy[BASE_PATH].target).toMatch(/^https?:\/\//);
  });

  it("sends a read under /v1 and answers the decoded body", async () => {
    const fetch = fakeFetch(answer({ body: { object: "list", data: [] } }));
    const page = await request("/render-jobs");
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(fetch.mock.calls[0][0]).toBe(`${BASE_PATH}/render-jobs`);
    expect(fetch.mock.calls[0][1].method).toBe("GET");
    expect(fetch.mock.calls[0][1].headers.accept).toContain(PROBLEM_MEDIA_TYPE);
    expect(page).toEqual({ object: "list", data: [] });
  });

  it("encodes a JSON body and keeps a header the caller set", async () => {
    const fetch = fakeFetch(answer({ status: 201, body: { id: "rnd_1" } }));
    await request("/render-jobs", {
      method: "POST",
      body: { template_id: "probe" },
      headers: { "idempotency-key": "one" },
    });
    const init = fetch.mock.calls[0][1];
    expect(init.method).toBe("POST");
    expect(init.body).toBe(JSON.stringify({ template_id: "probe" }));
    expect(init.headers["content-type"]).toBe("application/json");
    expect(init.headers["idempotency-key"]).toBe("one");
  });

  it("sends a FormData body as multipart without a JSON content type", async () => {
    const fetch = fakeFetch(answer({ status: 201, body: { id: "ast_1" } }));
    const form = new FormData();
    form.append("file", new Blob(["png"], { type: "image/png" }), "logo.png");
    await request("/assets", { method: "POST", body: form });
    const init = fetch.mock.calls[0][1];
    expect(init.method).toBe("POST");
    expect(init.body).toBe(form);
    expect(init.headers["content-type"]).toBeUndefined();
  });

  it("writes the query it is given and drops the values it is not", async () => {
    const fetch = fakeFetch(answer({ body: { object: "list", data: [] } }));
    await request("templates", { query: { page: 2, page_size: 20, filter: undefined } });
    const url = new URL(fetch.mock.calls[0][0], "http://example.test");
    expect(url.pathname).toBe(`${BASE_PATH}/templates`);
    expect(url.searchParams.get("page")).toBe("2");
    expect(url.searchParams.get("page_size")).toBe("20");
    expect(url.searchParams.has("filter")).toBe(false);
  });

  it("keeps a path already under the prefix and encodes the query it is given", () => {
    expect(url("/v1/render-jobs/rnd_1/output")).toBe("/v1/render-jobs/rnd_1/output");
    expect(url("render-jobs", { status: "completed", page: undefined })).toBe(
      `${BASE_PATH}/render-jobs?status=completed`,
    );
  });

  it("asks an absolute API URI of this origin by its path", () => {
    expect(url("http://backend:8000/v1/assets/ast_1/content")).toBe(
      "/v1/assets/ast_1/content",
    );
    expect(url("https://labels.example.test/v1/assets/ast_1/content")).toBe(
      "/v1/assets/ast_1/content",
    );
    expect(url("http://127.0.0.1:8011/v1/assets?page=1")).toBe("/v1/assets?page=1");
    expect(url("https://cdn.example.test/logo.png")).toBe("https://cdn.example.test/logo.png");
  });

  it("answers a 204 as null", async () => {
    fakeFetch(answer({ status: 204 }));
    await expect(request("/templates/probe", { method: "DELETE" })).resolves.toBeNull();
  });

  it("throws the problem document a rejected request carried", async () => {
    fakeFetch(
      answer({
        status: 422,
        type: PROBLEM_MEDIA_TYPE,
        body: {
          type: "https://openlabelserver.org/errors/validation-error",
          title: "Validation Error",
          status: 422,
          detail: "RenderSpec document failed schema validation.",
          instance: "/v1/templates",
          errors: [{ field: "width", message: "must be greater than 0" }],
        },
      }),
    );
    const failure = await request("/templates", { method: "POST", body: {} }).catch(
      (error) => error,
    );
    expect(failure).toBeInstanceOf(ApiProblem);
    expect(failure).toBeInstanceOf(Error);
    expect(failure.name).toBe("ApiProblem");
    expect(failure.status).toBe(422);
    expect(failure.type).toBe("https://openlabelserver.org/errors/validation-error");
    expect(failure.title).toBe("Validation Error");
    expect(failure.detail).toBe("RenderSpec document failed schema validation.");
    expect(failure.instance).toBe("/v1/templates");
    expect(failure.errors).toEqual([{ field: "width", message: "must be greater than 0" }]);
    expect(failure.message).toBe("RenderSpec document failed schema validation.");
  });

  it("reads a problem that states no detail by its title", async () => {
    fakeFetch(
      answer({
        status: 404,
        type: PROBLEM_MEDIA_TYPE,
        body: {
          type: "https://openlabelserver.org/errors/not-found",
          title: "Not Found",
          status: 404,
        },
      }),
    );
    const failure = await request("/templates/gone").catch((error) => error);
    expect(failure.message).toBe("Not Found");
    expect(failure.errors).toEqual([]);
  });

  it("still names the status when the failure is not a problem document", async () => {
    fakeFetch(answer({ status: 502, statusText: "Bad Gateway", body: "<html>x</html>", type: "text/html" }));
    const failure = await request("/info").catch((error) => error);
    expect(failure).toBeInstanceOf(ApiProblem);
    expect(failure.status).toBe(502);
    expect(failure.type).toBeUndefined();
    expect(failure.message).toBe("Bad Gateway");
    expect(failure.errors).toEqual([]);
  });

  it("answers the file a request carried, with the media type the server gave it", async () => {
    const response = {
      ok: true,
      status: 200,
      statusText: "",
      headers: { get: () => "application/pdf" },
      blob: async () => "pdf-bytes",
    };
    const fetch = fakeFetch(response);
    const file = await requestFile("/render-jobs/rnd_1/output");
    expect(fetch.mock.calls[0][0]).toBe(`${BASE_PATH}/render-jobs/rnd_1/output`);
    expect(fetch.mock.calls[0][1].headers.accept).toContain("application/pdf");
    expect(fetch.mock.calls[0][1].headers.accept).toContain("application/postscript");
    expect(file).toEqual({ blob: "pdf-bytes", type: "application/pdf" });
  });

  it("throws the problem document a rejected file request carried", async () => {
    fakeFetch(
      answer({
        status: 409,
        type: PROBLEM_MEDIA_TYPE,
        body: {
          type: "https://openlabelserver.org/errors/conflict",
          title: "Conflict",
          status: 409,
          detail: "The job holds no rendered file.",
        },
      }),
    );
    const failure = await requestFile("/render-jobs/rnd_1/output").catch((error) => error);
    expect(failure).toBeInstanceOf(ApiProblem);
    expect(failure.status).toBe(409);
    expect(failure.message).toBe("The job holds no rendered file.");
  });
});
