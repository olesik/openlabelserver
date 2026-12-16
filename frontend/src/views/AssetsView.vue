<template>
  <section class="assets">
    <h1>Assets</h1>
    <p>
      The files the server stores, one page at a time, newest first, as the Asset
      resource API §8.6 describes. Images, SVG artwork, fonts and other files that
      templates name appear here. Deleting an asset removes its bytes; a template
      that names it keeps its reference.
    </p>

    <!-- API §8.6 publishes `content_type` instead of §6.1's generic `filter`, so a
         chosen media type finds every stored asset of that type. -->
    <form class="assets__controls" @submit.prevent="find">
      <label>
        Content type
        <select v-model="filter" name="asset_content_type">
          <option value="">Any content type</option>
          <option v-for="type in CONTENT_TYPES" :key="type" :value="type">{{ type }}</option>
        </select>
      </label>
      <button type="submit" :disabled="loading">Find</button>
      <button type="button" :disabled="loading" @click="load()">Refresh</button>
    </form>

    <p v-if="done" class="assets__done" role="status">{{ done }}</p>

    <p v-if="problem" class="assets__problem" role="alert">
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

    <p v-if="loading">Reading assets…</p>
    <template v-else>
      <p v-if="assets.length === 0">
        <template v-if="filter">No asset matches the content type {{ filter }}.</template>
        <template v-else-if="pagination.total_items > 0">This page holds no asset.</template>
        <template v-else>No assets yet. Upload a file to store one.</template>
      </p>
      <template v-else>
        <p>
          {{ pagination.total_items }}
          {{ pagination.total_items === 1 ? "asset" : "assets" }}.
        </p>
        <table class="assets__table">
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">ID</th>
              <th scope="col">Content type</th>
              <th scope="col">Size</th>
              <th scope="col">SHA-256</th>
              <th scope="col">Created</th>
              <th scope="col">Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="asset in assets" :key="asset.id">
              <td>{{ asset.name ?? asset.id }}</td>
              <td>{{ asset.id }}</td>
              <td>{{ asset.content_type ?? "—" }}</td>
              <td>{{ sizeOf(asset) }}</td>
              <td><code class="assets__digest">{{ asset.sha256 ?? "—" }}</code></td>
              <td>{{ asset.created_at ?? "—" }}</td>
              <td class="assets__actions">
                <!-- One task at a time: the question takes the cell's place until the
                     writer confirms the delete or cancels it. -->
                <template v-if="confirming === asset.id">
                  <span class="assets__confirm" role="status">
                    Delete the asset {{ asset.name ?? asset.id }}? There is no undo.
                  </span>
                  <button
                    type="button"
                    :disabled="deleting === asset.id"
                    @click="deleteAsset(asset)"
                  >
                    {{ deleting === asset.id ? "Deleting…" : "Delete it" }}
                  </button>
                  <button
                    type="button"
                    :disabled="deleting === asset.id"
                    @click="confirming = null"
                  >
                    Cancel
                  </button>
                </template>
                <template v-else>
                  <a :href="downloadUrl(asset)" :download="asset.name || asset.id">Download</a>
                  <button type="button" @click="askDelete(asset)">Delete</button>
                </template>
              </td>
            </tr>
          </tbody>
        </table>

        <div v-if="pagination.total_pages > 1" class="assets__pager">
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

    <!-- API §8.6 stores the bytes of a multipart upload and answers the Asset it
         made: `file` is required, while `name` and `content_type` are optional. -->
    <form class="assets__upload" @submit.prevent="upload">
      <h2>Upload an asset</h2>
      <p class="assets__upload-hint">
        The file is required. The name and the content type hint are optional: when
        the hint is empty, the server reads the media type of the file. API §8.6
        accepts image/png, image/jpeg, image/svg+xml, font/ttf, font/otf and
        application/octet-stream, and stores the bytes as sent.
      </p>
      <label class="assets__field">
        File
        <input ref="fileInput" name="asset_file" type="file" @change="chooseFile" />
      </label>
      <label class="assets__field">
        Name
        <input v-model="uploadName" name="asset_name" />
      </label>
      <label class="assets__field">
        Content type hint
        <select v-model="uploadContentType" name="asset_upload_content_type">
          <option value="">Use the file's type</option>
          <option v-for="type in CONTENT_TYPES" :key="type" :value="type">{{ type }}</option>
        </select>
      </label>
      <button type="submit" :disabled="uploading">
        {{ uploading ? "Uploading…" : "Upload" }}
      </button>
      <p v-if="uploadNote" class="assets__upload-note" role="alert">{{ uploadNote }}</p>
      <p v-if="uploaded" class="assets__uploaded" role="status">{{ uploaded }}</p>
    </form>
  </section>
</template>

<script setup>
import { onMounted, ref } from "vue";

import { request, url } from "../api/client.js";

// API §8.6: the content types an asset may declare, in the order the spec lists them.
const CONTENT_TYPES = [
  "image/png",
  "image/jpeg",
  "image/svg+xml",
  "font/ttf",
  "font/otf",
  "application/octet-stream",
];

const assets = ref([]);
// The §6.2 envelope's own page and totals, so the pager and the count on screen
// describe the answer the server gave rather than the rows in hand.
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
// The content type the writer looks for, sent as the §8.6 `content_type` query
// parameter.
const filter = ref("");
// The asset whose delete waits for the writer to confirm it.
const confirming = ref(null);
const deleting = ref(null);
const done = ref(null);
// The values the upload form holds, and what its last attempt said.
const uploadFile = ref(null);
const fileInput = ref(null);
const uploadName = ref("");
const uploadContentType = ref("");
const uploading = ref(false);
const uploadNote = ref(null);
const uploaded = ref(null);

/**
 * One page of the stored assets (API §8.6), of those whose content type matches
 * the choice on screen when there is one.
 */
function read(page) {
  return request("/assets", {
    query: { page, content_type: filter.value || undefined },
  });
}

/**
 * Read one page and keep it, so the table, the pager and the count are the answer
 * the server gave. The filter travels with every page, so a pager step and a
 * Refresh keep the content type the writer chose.
 *
 * A page that comes back empty while an earlier page holds assets is a page the
 * catalog has outgrown — a delete that removed its last row, most often — so the
 * screen steps back one page rather than showing a page that no longer exists.
 */
async function load(page = pagination.value.page) {
  loading.value = true;
  problem.value = null;
  try {
    const answer = await read(page);
    const held =
      answer.data.length === 0 && answer.pagination.has_previous
        ? await read(answer.pagination.page - 1)
        : answer;
    assets.value = held.data;
    pagination.value = held.pagination;
  } catch (error) {
    problem.value = error;
    assets.value = [];
  } finally {
    loading.value = false;
  }
}

/** Read page one of the assets the chosen content type matches. */
function find() {
  load(1);
}

/** Hold the file the writer chose in the upload form. */
function chooseFile(event) {
  uploadFile.value = event.target.files?.[0] ?? null;
  uploadNote.value = null;
}

/**
 * Store the chosen file through `POST /v1/assets` (API §8.6), then read the page
 * again so the table shows what the server holds rather than an assumption the
 * upload worked.
 *
 * The form sends a multipart body with `file` always and `name` and `content_type`
 * only when the fields hold text, so the server falls back to the file's own name
 * and media type. A refused upload keeps the chosen values and shows the server's
 * problem document, with its §5.3 field errors.
 */
async function upload() {
  const file = uploadFile.value;
  if (!file) {
    uploadNote.value = "Choose a file to upload.";
    uploaded.value = null;
    return;
  }
  uploading.value = true;
  uploadNote.value = null;
  uploaded.value = null;
  problem.value = null;
  done.value = null;
  try {
    const form = new FormData();
    form.append("file", file);
    if (uploadName.value.trim()) {
      form.append("name", uploadName.value.trim());
    }
    if (uploadContentType.value) {
      form.append("content_type", uploadContentType.value);
    }
    const stored = await request("/assets", { method: "POST", body: form });
    uploaded.value = `Uploaded ${stored.name ?? file.name} as ${stored.id} (${stored.content_type ?? "unknown type"}, ${sizeOf(stored)}).`;
    uploadFile.value = null;
    uploadName.value = "";
    uploadContentType.value = "";
    if (fileInput.value) {
      fileInput.value.value = "";
    }
    await load();
  } catch (error) {
    problem.value = error;
  } finally {
    uploading.value = false;
  }
}

/** Ask before the delete, because the catalog has no undo for a removed asset. */
function askDelete(asset) {
  confirming.value = asset.id;
  done.value = null;
  problem.value = null;
}

/**
 * Delete the asset a row names through `DELETE /v1/assets/{asset_id}` (API §8.6),
 * then read the page again so the table is the server's answer.
 *
 * The operation answers `204` or the §5.2 `404` for an asset another writer
 * removed; a refusal keeps the server's own reason on screen.
 */
async function deleteAsset(asset) {
  deleting.value = asset.id;
  problem.value = null;
  done.value = null;
  try {
    await request(`/assets/${encodeURIComponent(asset.id)}`, { method: "DELETE" });
    done.value = `Deleted the asset ${asset.name ?? asset.id} with the id ${asset.id}.`;
    await load();
  } catch (error) {
    problem.value = error;
  } finally {
    deleting.value = null;
    confirming.value = null;
  }
}

/** The stored size in bytes, as Asset publishes it, or a dash. */
function sizeOf(asset) {
  if (typeof asset?.size_bytes !== "number") {
    return "—";
  }
  return `${asset.size_bytes} ${asset.size_bytes === 1 ? "byte" : "bytes"}`;
}

/**
 * The address an asset's bytes are served from: the `url` the resource published
 * when it gave one (API §8.6), else the content operation the API publishes. The
 * browser fetches the file directly, so the screen never decodes the bytes.
 */
function downloadUrl(asset) {
  return url(asset.url ?? `/assets/${encodeURIComponent(asset.id)}/content`);
}

onMounted(load);
</script>

<style scoped>
.assets__controls {
  display: flex;
  gap: 1rem;
  align-items: flex-end;
  margin: 1.5rem 0 1rem;
}

.assets__controls label {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.assets__problem {
  border-left: 3px solid #a33;
  padding-left: 0.75rem;
}

.assets__done {
  border-left: 3px solid #2f7a3f;
  padding-left: 0.75rem;
}

.assets__confirm {
  flex-basis: 100%;
  color: #7a2f2f;
}

.assets__table {
  border-collapse: collapse;
  margin-bottom: 1rem;
}

.assets__table th,
.assets__table td {
  text-align: left;
  padding: 0.35rem 1rem 0.35rem 0;
  border-bottom: 1px solid #d8d8d3;
  vertical-align: top;
}

.assets__digest {
  font-size: 0.8rem;
  word-break: break-all;
}

.assets__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  align-items: center;
}

.assets__pager {
  display: flex;
  gap: 1rem;
  align-items: center;
  margin-bottom: 1rem;
}

.assets__upload {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin-top: 2rem;
  padding-top: 1rem;
  border-top: 1px solid #c9c9c4;
}

.assets__upload h2 {
  flex-basis: 100%;
  margin: 0;
  font-size: 1.1rem;
}

.assets__upload-hint {
  flex-basis: 100%;
  margin: 0;
  color: #5b5b54;
}

.assets__upload-note {
  flex-basis: 100%;
  margin: 0;
  color: #a33;
}

.assets__uploaded {
  flex-basis: 100%;
  margin: 0;
  border-left: 3px solid #2f7a3f;
  padding-left: 0.75rem;
}

.assets__field {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}
</style>
