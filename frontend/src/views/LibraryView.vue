<template>
  <section class="library">
    <h1>Library</h1>
    <p>
      The templates the server stores, one page at a time, newest first. Open one
      in the editor to change it; this screen reads the catalog and stores nothing.
    </p>

    <div class="library__controls">
      <button type="button" :disabled="loading" @click="load()">Refresh</button>
    </div>

    <p v-if="problem" class="library__problem" role="alert">
      {{ problem.message }}
      <template v-if="problem.errors?.length">
        <span> The server named these fields:</span>
        <ul>
          <li v-for="entry in problem.errors" :key="`${entry.field} ${entry.message}`">
            <strong>{{ entry.field }}</strong>: {{ entry.message }}
          </li>
        </ul>
      </template>
    </p>

    <p v-if="loading">Reading templates…</p>
    <template v-else>
      <p v-if="templates.length === 0">
        <template v-if="pagination.total_items > 0">This page holds no template.</template>
        <template v-else>
          No templates yet. The editor stores a new one from the document it holds.
        </template>
      </p>
      <template v-else>
        <p>
          {{ total }} {{ total === 1 ? "template" : "templates" }}.
        </p>
        <table class="library__table">
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">ID</th>
              <th scope="col">Page</th>
              <th scope="col">Objects</th>
              <th scope="col">Updated</th>
              <th scope="col">Editor</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="entry in templates" :key="entry.id">
              <td>{{ entry.document?.name ?? entry.id }}</td>
              <td>{{ entry.id }}</td>
              <td>{{ pageOf(entry) }}</td>
              <td>{{ objectsOf(entry.document).length }}</td>
              <td>{{ entry.updated_at ?? entry.created_at }}</td>
              <td>
                <RouterLink :to="editorPath(entry)">Open</RouterLink>
              </td>
            </tr>
          </tbody>
        </table>

        <div v-if="pagination.total_pages > 1" class="library__pager">
          <button
            type="button"
            :disabled="!pagination.has_previous"
            @click="load(pagination.page - 1)"
          >
            Previous
          </button>
          <span>Page {{ pagination.page }} of {{ pagination.total_pages }}</span>
          <button
            type="button"
            :disabled="!pagination.has_next"
            @click="load(pagination.page + 1)"
          >
            Next
          </button>
        </div>
      </template>
    </template>
  </section>
</template>

<script setup>
import { onMounted, ref } from "vue";

import { request } from "../api/client.js";
import { objectsOf } from "../editor/document.js";

const templates = ref([]);
const total = ref(0);
const pagination = ref({
  page: 1,
  page_size: 20,
  total_items: 0,
  total_pages: 0,
  has_next: false,
  has_previous: false,
});
const loading = ref(false);
const problem = ref(null);

/**
 * Keep what one page of the §6.2 envelope says, so the pager and the count on
 * screen describe the answer the server gave rather than the rows in hand.
 */
function apply(answer) {
  templates.value = answer.data;
  total.value = answer.pagination.total_items;
  pagination.value = answer.pagination;
}

/**
 * Read one page of the stored templates (API §8.3). The server orders them
 * newest first, so page one is the work most recently stored.
 */
async function load(page = pagination.value.page) {
  loading.value = true;
  problem.value = null;
  try {
    apply(await request("/templates", { query: { page } }));
  } catch (error) {
    problem.value = error;
    templates.value = [];
  } finally {
    loading.value = false;
  }
}

/**
 * The page a template says it draws, in the millimetres RenderSpec §5 states.
 * A document without one is reported rather than guessed at.
 */
function pageOf(entry) {
  const page = entry.document?.page;
  if (typeof page?.width !== "number" || typeof page?.height !== "number") {
    return "—";
  }
  return `${page.width} × ${page.height} mm`;
}

/**
 * The editor, asked for the template this row holds. The editor reads that
 * query and opens the template, so this screen adds no interface of its own.
 */
function editorPath(entry) {
  return { path: "/editor", query: { template: entry.id } };
}

onMounted(load);
</script>

<style scoped>
.library__controls {
  display: flex;
  gap: 1rem;
  align-items: flex-end;
  margin: 1.5rem 0 1rem;
}

.library__problem {
  border-left: 3px solid #a33;
  padding-left: 0.75rem;
}

.library__table {
  border-collapse: collapse;
  margin-bottom: 1rem;
}

.library__table th,
.library__table td {
  text-align: left;
  padding: 0.35rem 1rem 0.35rem 0;
  border-bottom: 1px solid #d8d8d3;
  vertical-align: top;
}

.library__pager {
  display: flex;
  gap: 1rem;
  align-items: center;
  margin-bottom: 1rem;
}
</style>
