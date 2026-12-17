import { mount } from "@vue/test-utils";
import { createMemoryHistory, createRouter } from "vue-router";
import { describe, expect, it } from "vitest";

import App from "../src/App.vue";
import { routes } from "../src/router/index.js";

const screens = [
  { path: "/editor", heading: "Label editor" },
  { path: "/preview", heading: "Preview" },
  { path: "/library", heading: "Library" },
  { path: "/assets", heading: "Assets" },
  { path: "/stocks", heading: "Stocks" },
  { path: "/printers", heading: "Printers" },
  { path: "/calibrations", heading: "Calibration wizard" },
  { path: "/jobs", heading: "Jobs" },
  { path: "/print-jobs", heading: "Print jobs" },
];

function memoryRouter() {
  return createRouter({ history: createMemoryHistory(), routes });
}

describe("the nine screens", () => {
  it("lists exactly the routes the router declares", () => {
    const titled = routes.filter((route) => route.meta?.title);
    expect(screens.map((screen) => screen.path)).toEqual(
      titled.map((route) => route.path),
    );
  });

  it.each(screens)("renders $heading at $path", async ({ path, heading }) => {
    const router = memoryRouter();
    await router.push(path);
    await router.isReady();
    const wrapper = mount(App, { global: { plugins: [router] } });
    const headings = wrapper.findAll("main h1");
    expect(headings).toHaveLength(1);
    expect(headings[0].text()).toBe(heading);
  });

  it("opens the per-job render job page at /jobs/:job_id", async () => {
    const router = memoryRouter();
    await router.push("/jobs/rnd_7f3a9b2c");
    await router.isReady();
    const wrapper = mount(App, { global: { plugins: [router] } });
    const headings = wrapper.findAll("main h1");
    expect(headings).toHaveLength(1);
    expect(headings[0].text()).toBe("Render job");
  });

  it("uses input patterns the browser accepts on every screen", async () => {
    for (const { path } of screens) {
      const router = memoryRouter();
      await router.push(path);
      await router.isReady();
      const wrapper = mount(App, { global: { plugins: [router] } });
      for (const input of wrapper.findAll("main input[pattern]")) {
        const pattern = input.attributes("pattern");
        // HTML compiles `pattern` with the `v` flag; an invalid pattern is
        // ignored and a console error is logged instead of refusing the field.
        expect(
          () => new RegExp(`^(?:${pattern})$`, "v"),
          `${path} input ${input.attributes("name")} pattern ${pattern}`,
        ).not.toThrow();
      }
    }
  });
});
