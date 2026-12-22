<template>
  <section class="library">
    <h1>Library</h1>
    <p>
      The templates the server stores, one page at a time, newest first. Open one
      in the editor to change it, export it as JSON, or import a template JSON
      document into the catalog.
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
              <th scope="col">Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="entry in templates" :key="entry.id">
              <td>{{ entry.document?.name ?? entry.id }}</td>
              <td>{{ entry.id }}</td>
              <td>{{ pageOf(entry) }}</td>
              <td>{{ objectsOf(entry.document).length }}</td>
              <td>{{ entry.updated_at ?? entry.created_at }}</td>
              <td class="library__actions">
                <RouterLink :to="editorPath(entry)">Open</RouterLink>
                <button
                  type="button"
                  :disabled="exporting !== null"
                  @click="exportTemplate(entry)"
                >
                  {{ exporting === entry.id ? "Exporting…" : "Export JSON" }}
                </button>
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

    <form class="library__import" @submit.prevent="importTemplate">
      <h2>Import a template</h2>
      <p class="library__import-hint">
        Choose a JSON file that holds a RenderSpec document. The server validates it
        through POST /v1/templates and stores it under its own id. An id the catalog
        already holds is refused.
      </p>
      <label class="library__field">
        JSON file
        <input
          ref="fileInput"
          name="template_file"
          type="file"
          accept=".json,application/json"
          @change="chooseFile"
        />
      </label>
      <button type="submit" :disabled="importing">
        {{ importing ? "Importing…" : "Import" }}
      </button>
      <p v-if="importNote" class="library__import-note" role="alert">{{ importNote }}</p>
      <p v-if="imported" class="library__imported" role="status">{{ imported }}</p>
    </form>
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
// The template whose Export JSON read is on its way, if any.
const exporting = ref(null);
// The chosen import file and what its last attempt said.
const importFile = ref(null);
const fileInput = ref(null);
const importing = ref(false);
const importNote = ref(null);
const imported = ref(null);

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

/** Hold the JSON file the writer chose in the import form. */
function chooseFile(event) {
  importFile.value = event.target.files?.[0] ?? null;
  importNote.value = null;
  imported.value = null;
}

/**
 * Read one stored template through `GET /v1/templates/{template_id}` (API §8.3)
 * and save its RenderSpec document as `<id>.json`.
 *
 * The read operation is the template's own answer, so the exported file is what
 * the server stores now. A refused read keeps the server's problem on screen and
 * downloads nothing.
 */
async function exportTemplate(entry) {
  exporting.value = entry.id;
  problem.value = null;
  try {
    const stored = await request(`/templates/${encodeURIComponent(entry.id)}`);
    const body = stored?.document;
    if (body === null || typeof body !== "object" || Array.isArray(body)) {
      problem.value = new Error("The server answered a template without a document.");
      return;
    }
    const blob = new Blob([`${JSON.stringify(body, null, 2)}\n`], {
      type: "application/json",
    });
    const href = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = href;
    anchor.download = `${entry.id}.json`;
    document.body.append(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(href), 0);
  } catch (error) {
    problem.value = error;
  } finally {
    exporting.value = null;
  }
}

/**
 * Parse the chosen file as a RenderSpec JSON object and store it through
 * `POST /v1/templates` (API §8.3). The server validates the document and stores
 * it under `document.id`.
 *
 * A file that is not JSON or does not hold an object is refused here, before a
 * request is sent. A refusal from the server keeps the server's problem and the
 * chosen file. A stored template is read back from page one, newest first, so
 * the imported row is on screen.
 */
async function importTemplate() {
  const file = importFile.value;
  if (!file) {
    importNote.value = "Choose a template JSON file to import.";
    imported.value = null;
    return;
  }
  importing.value = true;
  importNote.value = null;
  imported.value = null;
  problem.value = null;
  try {
    let text;
    try {
      text = await file.text();
    } catch {
      importNote.value = "The chosen file could not be read.";
      return;
    }
    let body;
    try {
      body = JSON.parse(text);
    } catch {
      importNote.value = "The chosen file is not valid JSON.";
      return;
    }
    if (body === null || typeof body !== "object" || Array.isArray(body)) {
      importNote.value = "The chosen file must hold a JSON object.";
      return;
    }
    const stored = await request("/templates", { method: "POST", body });
    imported.value = `Imported ${stored.document?.name ?? stored.id} as ${stored.id}.`;
    importFile.value = null;
    if (fileInput.value) {
      fileInput.value.value = "";
    }
    await load(1);
  } catch (error) {
    problem.value = error;
  } finally {
    importing.value = false;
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

.library__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  align-items: center;
}

.library__pager {
  display: flex;
  gap: 1rem;
  align-items: center;
  margin-bottom: 1rem;
}

.library__import {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin-top: 2rem;
  padding-top: 1rem;
  border-top: 1px solid #c9c9c4;
}

.library__import h2 {
  flex-basis: 100%;
  margin: 0;
  font-size: 1.1rem;
}

.library__import-hint {
  flex-basis: 100%;
  margin: 0;
  color: #5b5b54;
}

.library__import-note {
  flex-basis: 100%;
  margin: 0;
  color: #a33;
}

.library__imported {
  flex-basis: 100%;
  margin: 0;
  border-left: 3px solid #2f7a3f;
  padding-left: 0.75rem;
}

.library__field {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}
</style>
