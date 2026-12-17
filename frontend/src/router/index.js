import { createRouter, createWebHistory } from "vue-router";

import AssetsView from "../views/AssetsView.vue";
import CalibrationsView from "../views/CalibrationsView.vue";
import EditorView from "../views/EditorView.vue";
import JobsView from "../views/JobsView.vue";
import LibraryView from "../views/LibraryView.vue";
import PreviewView from "../views/PreviewView.vue";
import PrintJobsView from "../views/PrintJobsView.vue";
import PrintersView from "../views/PrintersView.vue";
import RenderJobView from "../views/RenderJobView.vue";
import StocksView from "../views/StocksView.vue";

export const routes = [
  { path: "/", redirect: "/editor" },
  {
    path: "/editor",
    name: "editor",
    component: EditorView,
    meta: { title: "Editor" },
  },
  {
    path: "/preview",
    name: "preview",
    component: PreviewView,
    meta: { title: "Preview" },
  },
  {
    path: "/library",
    name: "library",
    component: LibraryView,
    meta: { title: "Library" },
  },
  {
    path: "/assets",
    name: "assets",
    component: AssetsView,
    meta: { title: "Assets" },
  },
  {
    path: "/stocks",
    name: "stocks",
    component: StocksView,
    meta: { title: "Stocks" },
  },
  {
    path: "/printers",
    name: "printers",
    component: PrintersView,
    meta: { title: "Printers" },
  },
  {
    path: "/calibrations",
    name: "calibrations",
    component: CalibrationsView,
    meta: { title: "Calibration" },
  },
  {
    path: "/jobs",
    name: "jobs",
    component: JobsView,
    meta: { title: "Jobs" },
  },
  {
    path: "/jobs/:job_id",
    name: "render-job",
    component: RenderJobView,
  },
  {
    path: "/print-jobs",
    name: "print-jobs",
    component: PrintJobsView,
    meta: { title: "Print jobs" },
  },
];

export default createRouter({
  history: createWebHistory(),
  routes,
});
