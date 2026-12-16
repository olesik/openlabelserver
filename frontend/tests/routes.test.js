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
  { path: "/jobs", heading: "Jobs" },
];

function memoryRouter() {
  return createRouter({ history: createMemoryHistory(), routes });
}

describe("the seven screens", () => {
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
});
