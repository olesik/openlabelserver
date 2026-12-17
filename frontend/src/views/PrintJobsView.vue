<template>
  <section class="print-jobs">
    <h1>Print jobs</h1>
    <p>
      The print jobs the server holds, one page at a time, newest first, as the
      PrintJob resource API §8.8 publishes. An open Details panel reads a pending
      job again once a second after each answer until it finishes; press Refresh
      to read the list again.
    </p>

    <form class="print-jobs__form" @submit.prevent="submit">
      <h2>Submit a print job</h2>
      <label class="print-jobs__field">
        Template ID
        <input
          v-model="templateId"
          name="template_id"
          required
          pattern="[a-zA-Z0-9_\-]+"
        />
      </label>
      <label class="print-jobs__field">
        Printer ID
        <input
          v-model="printerId"
          name="printer_id"
          required
          pattern="[a-zA-Z0-9_.:\-]+"
        />
      </label>
      <label class="print-jobs__field">
        Stock ID (optional)
        <input v-model="stockId" name="stock_id" pattern="[a-zA-Z0-9_\-]+" />
      </label>
      <label class="print-jobs__field">
        Calibration ID (optional)
        <input
          v-model="calibrationId"
          name="calibration_id"
          pattern="[a-zA-Z0-9_\-]+"
        />
      </label>
      <label class="print-jobs__field">
        Copies
        <input v-model="copies" name="copies" type="number" min="1" step="1" />
      </label>
      <button type="submit" :disabled="submitting">
        {{ submitting ? "Submitting…" : "Submit print job" }}
      </button>
      <p v-if="formNote" class="print-jobs__note" role="alert">{{ formNote }}</p>
    </form>

    <p v-if="accepted" class="print-jobs__accepted" role="status">
      Submitted {{ accepted.id }} with status {{ accepted.status }}.
    </p>
    <p v-if="cancelled" class="print-jobs__accepted" role="status">
      Cancelled {{ cancelled.id }}. The server now reports {{ cancelled.status }}.
    </p>
    <p v-if="problem" class="print-jobs__problem" role="alert">
      {{ problem.message }}
      <template v-if="problem.errors?.length">
        <span> The server named these fields:</span>
        <ul>
          <li
            v-for="entry in problem.errors"
            :key="`${entry.field} ${entry.code ?? ''} ${entry.message}`"
          >
            <strong>{{ entry.field }}</strong>: {{ entry.message }}
            <template v-if="entry.code"> ({{ entry.code }})</template>
            <template v-if="entry.context?.profiles?.length">
              Tied profiles: {{ entry.context.profiles.join(", ") }}.
            </template>
          </li>
        </ul>
      </template>
    </p>

    <div class="print-jobs__controls">
      <label class="print-jobs__field">
        Status
        <select v-model="status" name="status" @change="applyFilter">
          <option value="">All statuses</option>
          <option v-for="name in statuses" :key="name" :value="name">{{ name }}</option>
        </select>
      </label>
      <button type="button" :disabled="loading" @click="load()">Refresh</button>
    </div>

    <p v-if="loading">Reading print jobs…</p>
    <template v-else>
      <p v-if="jobs.length === 0">
        <template v-if="status">No print job holds the status {{ status }}.</template>
        <template v-else-if="pagination.total_items > 0">
          This page holds no print job.
        </template>
        <template v-else>No print jobs yet.</template>
      </p>
      <template v-else>
        <p>
          {{ pagination.total_items }} print
          {{ pagination.total_items === 1 ? "job" : "jobs" }}{{ status ? ` with the status ${status}` : "" }}.
        </p>
        <table class="print-jobs__table">
          <thead>
            <tr>
              <th scope="col">Job</th>
              <th scope="col">Status</th>
              <th scope="col">Printer</th>
              <th scope="col">Template</th>
              <th scope="col">Stock</th>
              <th scope="col">Calibration</th>
              <th scope="col">Copies</th>
              <th scope="col">Progress</th>
              <th scope="col">Failure</th>
              <th scope="col">Created</th>
              <th scope="col">Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="job in jobs" :key="job.id">
              <td>{{ job.id }}</td>
              <td>{{ job.status }}</td>
              <td>{{ job.printer_id ?? "—" }}</td>
              <td>{{ job.template_id ?? "—" }}</td>
              <td>{{ job.stock_id ?? "—" }}</td>
              <td>{{ job.calibration_id ?? "—" }}</td>
              <td>{{ job.copies ?? "—" }}</td>
              <td>{{ progressOf(job) }}</td>
              <td>{{ failureOf(job) }}</td>
              <td>{{ job.created_at ?? "—" }}</td>
              <td class="print-jobs__actions">
                <button type="button" @click="readJob(job)">Details</button>
                <button
                  v-if="canCancel(job)"
                  type="button"
                  :disabled="cancelling === job.id"
                  @click="cancel(job)"
                >
                  {{ cancelling === job.id ? "Cancelling…" : "Cancel" }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>

        <div v-if="pagination.total_pages > 1" class="print-jobs__pager">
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

    <!-- API §8.8 publishes GET /print-jobs/{job_id}, so the Details action reads
         the job again rather than copying what the list row last stated. -->
    <section v-if="active" class="print-jobs__detail" aria-live="polite">
      <h2>Print job {{ active.id }}</h2>
      <p v-if="detailLoading">Reading the print job…</p>
      <dl v-else-if="detail" class="print-jobs__detail-list">
        <dt>Status</dt>
        <dd>{{ detail.status ?? "—" }}</dd>
        <dt>Progress</dt>
        <dd>{{ progressOf(detail) }}</dd>
        <dt>Printer</dt>
        <dd>{{ detail.printer_id ?? "—" }}</dd>
        <dt>Template</dt>
        <dd>{{ detail.template_id ?? "—" }}</dd>
        <dt>Stock</dt>
        <dd>{{ detail.stock_id ?? "—" }}</dd>
        <dt>Calibration</dt>
        <dd>{{ detail.calibration_id ?? "—" }}</dd>
        <dt>Copies</dt>
        <dd>{{ detail.copies ?? "—" }}</dd>
        <dt>Created</dt>
        <dd>{{ detail.created_at ?? "—" }}</dd>
        <dt>Updated</dt>
        <dd>{{ detail.updated_at ?? "—" }}</dd>
        <dt>Completed</dt>
        <dd>{{ detail.completed_at ?? "—" }}</dd>
        <dt>Failure</dt>
        <dd>{{ failureOf(detail) }}</dd>
      </dl>
      <button type="button" @click="closeDetail">Close</button>
    </section>
  </section>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref } from "vue";

import { request } from "../api/client.js";

// An open pending detail reads itself again one second after each answer.
const POLL_MS = 1000;

// API Spec §8.8: the statuses a print job holds, which `status` filters on.
const statuses = ["queued", "rendering", "printing", "completed", "failed", "cancelled"];

// A print job the lifecycle still lets reach `cancelled`: §8.8 reaches it from
// `queued`, `rendering` or `printing`; a finished one is the `409` the cancel
// operation publishes rather than a button on this screen.
const cancellable = new Set(["queued", "rendering", "printing"]);

// OpenAPI's PrintJobCreateRequest patterns for the references a submission names.
const JOB_REFERENCE = /^[a-zA-Z0-9_-]+$/;
const PRINTER_REFERENCE = /^[a-zA-Z0-9_.:-]+$/;

const jobs = ref([]);
const pagination = ref({
  page: 1,
  page_size: 20,
  total_items: 0,
  total_pages: 0,
  has_next: false,
  has_previous: false,
});
const loading = ref(false);
const submitting = ref(false);
const cancelling = ref(null);
const problem = ref(null);
const formNote = ref(null);
const accepted = ref(null);
const cancelled = ref(null);
const status = ref("");
const templateId = ref("");
const printerId = ref("");
const stockId = ref("");
const calibrationId = ref("");
const copies = ref("1");
// The job whose detail panel is open, what GET /print-jobs/{job_id} answered,
// and whether that read is still on its way.
const active = ref(null);
const detail = ref(null);
const detailLoading = ref(false);
let detailRequest = 0;
let pollTimer = null;
let screenActive = true;

/** Stop the automatic details read this screen scheduled, if any. */
function clearDetailPoll() {
  if (pollTimer !== null) {
    clearTimeout(pollTimer);
    pollTimer = null;
  }
}

/**
 * Read the open job's details again after one interval while the job is
 * pending. A finished detail stops without another request.
 */
function scheduleDetailPoll() {
  clearDetailPoll();
  if (!screenActive || !active.value || !detail.value || !canCancel(detail.value)) {
    return;
  }
  const requestId = detailRequest;
  pollTimer = setTimeout(() => {
    pollTimer = null;
    if (
      requestId === detailRequest &&
      screenActive &&
      active.value &&
      detail.value &&
      canCancel(detail.value)
    ) {
      readJob(active.value, { quiet: true });
    }
  }, POLL_MS);
}

/**
 * Keep what one page of the §6.2 envelope says, so the pager and the counts on
 * screen describe the answer the server gave rather than the rows in hand.
 */
function apply(answer) {
  jobs.value = answer.data;
  pagination.value = answer.pagination;
}

/** Read one page of the print jobs the filter names (API §6.1 and §8.8). */
function read(page) {
  return request("/print-jobs", {
    query: { page, status: status.value || undefined },
  });
}

/**
 * Read one page, newest first as the server orders them.
 *
 * A page that came back empty while earlier pages have jobs is a page the list
 * has outgrown — a cancel that moved its last row out of the status filter, most
 * often — so the screen steps back one page instead of reporting an empty catalog.
 */
async function load(page = pagination.value.page) {
  loading.value = true;
  problem.value = null;
  try {
    const answer = await read(page);
    if (answer.data.length === 0 && answer.pagination.has_previous) {
      apply(await read(answer.pagination.page - 1));
    } else {
      apply(answer);
    }
  } catch (error) {
    problem.value = error;
  } finally {
    loading.value = false;
  }
}

/** Read page one of the status the filter names. */
function applyFilter() {
  accepted.value = null;
  cancelled.value = null;
  formNote.value = null;
  closeDetail();
  load(1);
}

/**
 * The submission body the form states, or the note naming the field it refuses.
 *
 * Every field comes from OpenAPI's `PrintJobCreateRequest` (§8.8): `template_id`
 * and `printer_id` are required, `stock_id` and `calibration_id` are left out
 * when empty so the server selects or uses no profile, and `copies` is a whole
 * number of at least 1. The screen submits a stored template and offers no
 * inline document or `data` list.
 */
function submissionOf() {
  const template = templateId.value.trim();
  if (!template) {
    return { note: "Enter the id of the template to print." };
  }
  if (!JOB_REFERENCE.test(template)) {
    return {
      note: "The template id must use letters, numbers, underscores and hyphens (§8.8).",
    };
  }
  const printer = printerId.value.trim();
  if (!printer) {
    return { note: "Enter the id of the printer that will print the job." };
  }
  if (!PRINTER_REFERENCE.test(printer)) {
    return {
      note: "The printer id must use letters, numbers, underscores, dots, colons and hyphens (§8.8).",
    };
  }
  const stock = stockId.value.trim();
  if (stock && !JOB_REFERENCE.test(stock)) {
    return {
      note: "The stock id must use letters, numbers, underscores and hyphens (§8.8).",
    };
  }
  const calibration = calibrationId.value.trim();
  if (calibration && !JOB_REFERENCE.test(calibration)) {
    return {
      note: "The calibration id must use letters, numbers, underscores and hyphens (§8.8).",
    };
  }
  const rawCopies = String(copies.value ?? "").trim();
  const count = Number(rawCopies);
  if (rawCopies === "" || !Number.isInteger(count) || count < 1) {
    return { note: "Copies must be a whole number of at least 1 (§8.8)." };
  }
  const body = { template_id: template, printer_id: printer, copies: count };
  if (stock) {
    body.stock_id = stock;
  }
  if (calibration) {
    body.calibration_id = calibration;
  }
  return { body };
}

/**
 * Submit one print job through `POST /v1/print-jobs` (API §8.8), then read page
 * one, where the server lists it, so the row shown is the one it stored.
 */
async function submit() {
  if (submitting.value) {
    return;
  }
  const checked = submissionOf();
  if (checked.note) {
    formNote.value = checked.note;
    problem.value = null;
    accepted.value = null;
    cancelled.value = null;
    return;
  }
  submitting.value = true;
  formNote.value = null;
  problem.value = null;
  accepted.value = null;
  cancelled.value = null;
  try {
    accepted.value = await request("/print-jobs", {
      method: "POST",
      body: checked.body,
    });
    closeDetail();
    await load(1);
  } catch (error) {
    problem.value = error;
  } finally {
    submitting.value = false;
  }
}

function canCancel(job) {
  return cancellable.has(job.status);
}

/**
 * Cancel a pending job through `DELETE /v1/print-jobs/{job_id}` (API §8.8),
 * then read the page again so the status on screen is the one the server
 * recorded rather than an assumption about the cancel having taken effect.
 */
async function cancel(job) {
  cancelling.value = job.id;
  problem.value = null;
  accepted.value = null;
  cancelled.value = null;
  try {
    cancelled.value = await request(`/print-jobs/${encodeURIComponent(job.id)}`, {
      method: "DELETE",
    });
    if (active.value?.id === job.id) {
      closeDetail();
    }
    await load();
  } catch (error) {
    problem.value = error;
  } finally {
    cancelling.value = null;
  }
}

/**
 * Read one job through `GET /v1/print-jobs/{job_id}` (API §8.8) and show what
 * the server states, including the §5.5 error of a failed job. An automatic
 * read keeps the open details on screen and schedules the next read while the
 * job is still pending.
 */
async function readJob(job, { quiet = false } = {}) {
  clearDetailPoll();
  const requestId = ++detailRequest;
  if (!quiet) {
    active.value = job;
    detail.value = null;
    detailLoading.value = true;
    problem.value = null;
    accepted.value = null;
    cancelled.value = null;
  }
  try {
    const answer = await request(`/print-jobs/${encodeURIComponent(job.id)}`);
    if (requestId === detailRequest) {
      detail.value = answer;
      problem.value = null;
      scheduleDetailPoll();
    }
  } catch (error) {
    if (requestId === detailRequest) {
      clearDetailPoll();
      problem.value = error;
      detail.value = null;
    }
  } finally {
    if (requestId === detailRequest) {
      detailLoading.value = false;
    }
  }
}

/** Close the detail panel and ignore any answer still on its way. */
function closeDetail() {
  clearDetailPoll();
  detailRequest += 1;
  active.value = null;
  detail.value = null;
  detailLoading.value = false;
}

/** The progress a job states as a percentage, or a dash when it states none. */
function progressOf(job) {
  return typeof job?.progress === "number" ? `${job.progress}%` : "—";
}

/** The §5.5 error a failed job carries, in the server's own words. */
function failureOf(job) {
  const error = job?.error;
  if (!error) {
    return "—";
  }
  return error.message ?? error.detail ?? error.type ?? "—";
}

onMounted(load);

onBeforeUnmount(() => {
  screenActive = false;
  closeDetail();
});
</script>

<style scoped>
.print-jobs__form {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin: 1.5rem 0;
}

.print-jobs__form h2 {
  flex-basis: 100%;
  margin: 0;
  font-size: 1rem;
}

.print-jobs__field {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.print-jobs__controls {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin: 1.5rem 0 1rem;
}

.print-jobs__note {
  flex-basis: 100%;
  margin: 0;
  color: #a33;
}

.print-jobs__problem {
  border-left: 3px solid #a33;
  padding-left: 0.75rem;
}

.print-jobs__accepted {
  border-left: 3px solid #2f7a3f;
  padding-left: 0.75rem;
}

.print-jobs__table {
  border-collapse: collapse;
  margin-bottom: 1rem;
}

.print-jobs__table th,
.print-jobs__table td {
  text-align: left;
  padding: 0.35rem 1rem 0.35rem 0;
  border-bottom: 1px solid #d8d8d3;
  vertical-align: top;
}

.print-jobs__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  align-items: center;
}

.print-jobs__pager {
  display: flex;
  gap: 1rem;
  align-items: center;
  margin-bottom: 1rem;
}

.print-jobs__detail {
  margin-top: 2rem;
  padding-top: 1rem;
  border-top: 1px solid #c9c9c4;
}

.print-jobs__detail h2 {
  margin: 0 0 0.75rem;
  font-size: 1.1rem;
}

.print-jobs__detail-list {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 0.35rem 1rem;
  margin: 0 0 1rem;
}

.print-jobs__detail-list dt {
  font-weight: 600;
}

.print-jobs__detail-list dd {
  margin: 0;
}
</style>
