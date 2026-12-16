<template>
  <section class="printers">
    <h1>Printers</h1>
    <p>
      The printer queues the server discovered, one page at a time, as the Printer
      resource API §8.9 describes. Each row states what discovery recorded for the
      queue; the Capabilities button reads the media sizes and options the printer
      reported.
    </p>

    <!-- API §8.9 publishes `POST /printers/discover`, which asks the CUPS server
         for its queues and records them; the list is read again after it so the
         table shows what the server holds. -->
    <div class="printers__controls">
      <button type="button" :disabled="discovering" @click="discover">
        {{ discovering ? "Discovering…" : "Discover printers" }}
      </button>
      <button type="button" :disabled="loading" @click="load()">Refresh</button>
    </div>

    <p v-if="discovered" class="printers__done" role="status">{{ discovered }}</p>

    <p v-if="problem" class="printers__problem" role="alert">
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

    <p v-if="loading">Reading printers…</p>
    <template v-else>
      <p v-if="printers.length === 0">
        <template v-if="pagination.total_items > 0">This page holds no printer.</template>
        <template v-else>
          No printers yet. Discover printers to find the queues the CUPS server reports.
        </template>
      </p>
      <template v-else>
        <p>
          {{ pagination.total_items }}
          {{ pagination.total_items === 1 ? "printer" : "printers" }}.
        </p>
        <table class="printers__table">
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">ID</th>
              <th scope="col">State</th>
              <th scope="col">Make and model</th>
              <th scope="col">Connection</th>
              <th scope="col">Accepting jobs</th>
              <th scope="col">Created</th>
              <th scope="col">Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="printer in printers" :key="idOf(printer)">
              <td>{{ printer.name ?? idOf(printer) }}</td>
              <td>{{ idOf(printer) }}</td>
              <td>{{ printer.state ?? "—" }}</td>
              <td>{{ modelOf(printer) }}</td>
              <td>{{ printer.connection ?? "—" }}</td>
              <td>{{ yesNo(printer.is_accepting_jobs) }}</td>
              <td>{{ printer.created_at ?? "—" }}</td>
              <td class="printers__actions">
                <button type="button" @click="readCapabilities(printer)">Capabilities</button>
              </td>
            </tr>
          </tbody>
        </table>

        <div v-if="pagination.total_pages > 1" class="printers__pager">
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

    <!-- API §8.9's capabilities operation answers what discovery recorded for one
         printer: the media sizes, resolutions and the two flags it reported. A
         capability the printer never reported shows a dash rather than a guess. -->
    <section v-if="active" class="printers__capabilities" aria-live="polite">
      <h2>Capabilities of {{ active.name ?? idOf(active) }}</h2>
      <p v-if="capabilitiesLoading">Reading capabilities…</p>
      <template v-else-if="capabilities">
        <p v-if="capabilities.media_sizes?.length" class="printers__note">
          Media sizes the printer reports:
        </p>
        <table v-if="capabilities.media_sizes?.length" class="printers__media">
          <thead>
            <tr>
              <th scope="col">Media</th>
              <th scope="col">Size</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(size, index) in capabilities.media_sizes" :key="`${size.name} ${index}`">
              <td>{{ size.name ?? "—" }}</td>
              <td>{{ mediaSizeOf(size) }}</td>
            </tr>
          </tbody>
        </table>
        <p v-else class="printers__note">The printer reports no media size.</p>
        <p>
          Resolutions:
          <strong class="printers__resolutions">{{ resolutionsOf(capabilities) }}</strong>
        </p>
        <p>
          Color supported:
          <strong class="printers__color">{{ yesNo(capabilities.color_supported) }}</strong>.
          Two-sided supported:
          <strong class="printers__duplex">{{ yesNo(capabilities.duplex_supported) }}</strong>.
        </p>
      </template>
      <button type="button" @click="closeCapabilities">Close</button>
    </section>
  </section>
</template>

<script setup>
import { onMounted, ref } from "vue";

import { request } from "../api/client.js";

// The §6.2 envelope's own page and totals, so the pager and the count on screen
// describe the answer the server gave rather than the rows in hand.
const printers = ref([]);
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
const discovering = ref(false);
const discovered = ref(null);
// The printer whose capabilities are on screen, and what the last read answered.
const active = ref(null);
const capabilities = ref(null);
const capabilitiesLoading = ref(false);
// Answers a read that a newer press or Close made stale, so a slow answer cannot
// replace the panel of another printer.
let capabilitiesRequest = 0;

/**
 * One page of the discovered printers (API §8.9) in the §6.2 envelope. The
 * operation publishes no filter or sort parameter, so the page number is the only
 * query value.
 */
function read(page) {
  return request("/printers", { query: { page } });
}

/** Read one page and keep it, so the table, the pager and the count are the server's. */
async function load(page = pagination.value.page) {
  loading.value = true;
  problem.value = null;
  try {
    const answer = await read(page);
    printers.value = answer.data;
    pagination.value = answer.pagination;
  } catch (error) {
    problem.value = error;
    printers.value = [];
  } finally {
    loading.value = false;
  }
}

/**
 * Ask the server to ask the CUPS server for its queues through
 * `POST /v1/printers/discover` (API §8.9), then read the page again so the table
 * shows what the server recorded.
 *
 * The operation answers `PrinterDiscoveryResult` — how many queues were found,
 * the printers added and the identifiers removed — or the §5.2 `503` when the
 * CUPS server cannot be asked. A refusal keeps the rows on screen and shows the
 * server's own reason.
 */
async function discover() {
  discovering.value = true;
  problem.value = null;
  discovered.value = null;
  try {
    const result = await request("/printers/discover", { method: "POST" });
    discovered.value = discoveryNote(result);
    await load();
  } catch (error) {
    problem.value = error;
  } finally {
    discovering.value = false;
  }
}

/** The line that states what one discovery pass found, added and removed. */
function discoveryNote(result) {
  const count = result?.discovered ?? 0;
  const added = (result?.added ?? []).map((printer) => idOf(printer));
  const removed = result?.removed ?? [];
  const parts = [`Discovery found ${count} ${count === 1 ? "queue" : "queues"}.`];
  parts.push(added.length ? `Added: ${added.join(", ")}.` : "Added no printer.");
  parts.push(removed.length ? `Removed: ${removed.join(", ")}.` : "Removed no printer.");
  return parts.join(" ");
}

/**
 * Read one printer's capabilities through
 * `GET /v1/printers/{printer_id}/capabilities` (API §8.9) and show them under the
 * table. A refusal keeps the server's reason on screen.
 */
async function readCapabilities(printer) {
  const requestId = ++capabilitiesRequest;
  active.value = printer;
  capabilities.value = null;
  capabilitiesLoading.value = true;
  problem.value = null;
  discovered.value = null;
  try {
    const answer = await request(
      `/printers/${encodeURIComponent(idOf(printer))}/capabilities`,
    );
    if (requestId === capabilitiesRequest) {
      capabilities.value = answer;
    }
  } catch (error) {
    if (requestId === capabilitiesRequest) {
      problem.value = error;
    }
  } finally {
    if (requestId === capabilitiesRequest) {
      capabilitiesLoading.value = false;
    }
  }
}

/** Close the capabilities panel and ignore any answer still on its way. */
function closeCapabilities() {
  capabilitiesRequest += 1;
  active.value = null;
  capabilities.value = null;
  capabilitiesLoading.value = false;
}

/** The printer id the Printer schema and CalibrationSpec share (API §8.9). */
function idOf(printer) {
  return printer?.identifier ?? printer?.id;
}

/** The make and model the resource states, or a dash when it states none. */
function modelOf(printer) {
  const words = [printer?.make, printer?.model].filter(Boolean);
  return words.length ? words.join(" ") : "—";
}

/** A boolean capability as Yes or No; one the printer never reported is a dash. */
function yesNo(value) {
  if (value === true) {
    return "Yes";
  }
  if (value === false) {
    return "No";
  }
  return "—";
}

/** One media size as width × height in millimetres, a missing side as a dash. */
function mediaSizeOf(size) {
  const width = size?.width_mm;
  const height = size?.height_mm;
  if (typeof width !== "number" && typeof height !== "number") {
    return "—";
  }
  return `${width ?? "—"} × ${height ?? "—"} mm`;
}

/** The resolutions the printer reports, in dots per inch, or a dash. */
function resolutionsOf(answer) {
  const values = answer?.resolutions ?? [];
  return values.length ? `${values.join(", ")} dpi` : "—";
}

onMounted(() => load());
</script>

<style scoped>
.printers__controls {
  display: flex;
  gap: 1rem;
  align-items: center;
  margin: 1.5rem 0 1rem;
}

.printers__problem {
  border-left: 3px solid #a33;
  padding-left: 0.75rem;
}

.printers__done {
  border-left: 3px solid #2f7a3f;
  padding-left: 0.75rem;
}

.printers__table,
.printers__media {
  border-collapse: collapse;
  margin-bottom: 1rem;
}

.printers__table th,
.printers__table td,
.printers__media th,
.printers__media td {
  text-align: left;
  padding: 0.35rem 1rem 0.35rem 0;
  border-bottom: 1px solid #d8d8d3;
  vertical-align: top;
}

.printers__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  align-items: center;
}

.printers__pager {
  display: flex;
  gap: 1rem;
  align-items: center;
  margin-bottom: 1rem;
}

.printers__capabilities {
  margin-top: 2rem;
  padding-top: 1rem;
  border-top: 1px solid #c9c9c4;
}

.printers__capabilities h2 {
  margin: 0 0 0.75rem;
  font-size: 1.1rem;
}

.printers__note {
  color: #5b5b54;
}
</style>
