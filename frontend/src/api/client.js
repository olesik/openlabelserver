/**
 * The `/v1` REST API client (API Spec §2.2 and §5.1).
 *
 * The browser calls the API under `/v1`, and the dev server forwards that prefix to
 * the backend (`vite.config.js`), so the app and the API share one origin and the
 * browser's cross-origin rule does not apply. A request the server rejects throws
 * `ApiProblem`, built from the RFC 9457 problem document API §5.1 requires, so a
 * screen can show the reasons the server gave instead of a generic failure.
 */

// API Spec §2.2: the URI major version is the compatibility boundary this client speaks.
export const BASE_PATH = "/v1";

// API Spec §5.1: every error response uses this media type.
export const PROBLEM_MEDIA_TYPE = "application/problem+json";

/**
 * The RFC 9457 problem document a rejected request carried.
 *
 * `message` is the `detail` when the server gave one, else the `title`, so an
 * uncaught problem still reads as the server's own words. `errors` holds the §5.3
 * field-level entries, each with a `field` and a `message`.
 */
export class ApiProblem extends Error {
  constructor(problem, status) {
    super(problem.detail || problem.title || `The API answered ${status}.`);
    this.name = "ApiProblem";
    this.type = problem.type;
    this.title = problem.title;
    this.status = problem.status ?? status;
    this.detail = problem.detail;
    this.instance = problem.instance;
    this.errors = problem.errors ?? [];
  }
}

/**
 * The address the browser asks for one API target.
 *
 * A path that already starts with `BASE_PATH` is kept as it is, so the
 * `output_url` a resource publishes (`/v1/render-jobs/rnd_1/output`) is not
 * prefixed a second time. An absolute API URI the server published — an asset's
 * `url`, say — is asked of this same origin by its path, because behind the
 * frontend server the host such a URI names is the backend's own address, which
 * the browser cannot reach. An absolute URL outside the API is left as it is.
 * `query` drops `undefined` and `null` values, so an omitted filter is not written
 * as the string `undefined`.
 */
export function url(path, query) {
  const search = new URLSearchParams();
  for (const [name, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== null) {
      search.append(name, String(value));
    }
  }
  const text = search.toString();
  if (/^https?:\/\//i.test(path)) {
    const absolute = new URL(path);
    const under = absolute.pathname === BASE_PATH || absolute.pathname.startsWith(`${BASE_PATH}/`);
    if (!under) {
      return path;
    }
    return `${absolute.pathname}${absolute.search}${text ? `&${text}` : ""}`;
  }
  const suffix = path.startsWith("/") ? path : `/${path}`;
  const under = suffix === BASE_PATH || suffix.startsWith(`${BASE_PATH}/`);
  return `${under ? "" : BASE_PATH}${suffix}${text ? `?${text}` : ""}`;
}

function mediaType(response) {
  const stated = response.headers.get("content-type") ?? "";
  return stated.split(";", 1)[0].trim().toLowerCase();
}

async function decoded(response) {
  const text = await response.text();
  if (!text) {
    return null;
  }
  const type = mediaType(response);
  if (type === PROBLEM_MEDIA_TYPE || type === "application/json" || type.endsWith("+json")) {
    try {
      return JSON.parse(text);
    } catch {
      // A body that names JSON but is not: keep the text rather than hide the failure.
      return text;
    }
  }
  return text;
}

function problem(body, response) {
  const document =
    body !== null && typeof body === "object" && !Array.isArray(body) ? body : {};
  const fallback = { title: response.statusText || `HTTP ${response.status}` };
  return new ApiProblem({ ...fallback, ...document }, response.status);
}

/**
 * Send one request to the API and answer the decoded body, or throw `ApiProblem`.
 *
 * `body` is a JSON value, so the caller never encodes it; a `204` answers `null`,
 * because there is nothing to decode. A `FormData` body is sent as it is, so an
 * upload (API §8.6) is multipart and the browser sets the boundary in its
 * `content-type` header. `query` drops `undefined` and `null` values, so an
 * omitted filter is not written as the string `undefined`. Use `url()` for a
 * target the browser loads itself, such as a download link, which is not decoded.
 */
export async function request(path, options = {}) {
  const { method = "GET", body, query, headers = {} } = options;
  const init = {
    method,
    headers: { accept: `application/json, ${PROBLEM_MEDIA_TYPE}`, ...headers },
  };
  if (body !== undefined) {
    if (typeof FormData !== "undefined" && body instanceof FormData) {
      init.body = body;
    } else {
      init.headers["content-type"] = init.headers["content-type"] ?? "application/json";
      init.body = JSON.stringify(body);
    }
  }
  const response = await fetch(url(path, query), init);
  const content = await decoded(response);
  if (!response.ok) {
    throw problem(content, response);
  }
  return content;
}

/**
 * Send one request and answer the file it carried, or throw `ApiProblem`.
 *
 * A rendered page is a PDF or PostScript file, which `request()` cannot answer
 * because it decodes JSON. The answer is the blob and the media type the server
 * gave it, so a screen can show a PDF and hand a PostScript file over to the
 * browser's download. A rejected request still carries the §5.1 problem
 * document, so its reasons survive here too.
 */
export async function requestFile(path, options = {}) {
  const { method = "GET", query, headers = {} } = options;
  const init = {
    method,
    headers: {
      accept: `application/pdf, application/postscript, ${PROBLEM_MEDIA_TYPE}`,
      ...headers,
    },
  };
  const response = await fetch(url(path, query), init);
  if (!response.ok) {
    throw problem(await decoded(response), response);
  }
  return {
    blob: await response.blob(),
    type: mediaType(response) || "application/octet-stream",
  };
}
