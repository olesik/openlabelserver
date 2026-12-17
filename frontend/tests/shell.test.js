import { mount } from "@vue/test-utils";
import { createMemoryHistory, createRouter } from "vue-router";
import { describe, expect, it } from "vitest";

import App from "../src/App.vue";
import { routes } from "../src/router/index.js";

function memoryRouter() {
  return createRouter({ history: createMemoryHistory(), routes });
}

const sections = routes.filter((route) => route.meta?.title);

describe("the application shell", () => {
  it("declares one titled screen per section", () => {
    expect(sections.map((route) => route.meta.title)).toEqual([
      "Editor",
      "Preview",
      "Library",
      "Assets",
      "Stocks",
      "Printers",
      "Calibration",
      "Jobs",
      "Print jobs",
    ]);
  });

  it("sends the root path to the editor", async () => {
    const router = memoryRouter();
    await router.push("/");
    await router.isReady();
    expect(router.currentRoute.value.path).toBe("/editor");
  });

  it("links every section and routes the paths it links", async () => {
    const router = memoryRouter();
    await router.push("/editor");
    await router.isReady();
    const wrapper = mount(App, { global: { plugins: [router] } });
    const links = wrapper.findAll("nav a");
    expect(links.map((link) => link.text())).toEqual(
      sections.map((route) => route.meta.title),
    );
    expect(links.map((link) => link.attributes("href"))).toEqual(
      sections.map((route) => route.path),
    );
  });

  it.each(sections)("renders a screen at $path", async ({ path }) => {
    const router = memoryRouter();
    await router.push(path);
    await router.isReady();
    const wrapper = mount(App, { global: { plugins: [router] } });
    expect(wrapper.find("main h1").exists()).toBe(true);
  });
});
