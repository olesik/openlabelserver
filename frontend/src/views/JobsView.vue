<template>
  <section class="jobs">
    <h1>Jobs</h1>
    <p>
      The render jobs the server holds, one page at a time, newest first. Each
      pending job reads this page again once a second after each answer until it
      finishes; press Refresh to read it now.
    </p>

    <form class="jobs__form" @submit.prevent="submit">
      <h2>Submit a render job</h2>
      <label class="jobs__field">
        Template ID
        <input
          v-model="templateId"
          name="template_id"
          required
          pattern="[a-zA-Z0-9_\-]+"
        />
      </label>
      <label class="jobs__field">
        Output format
        <select v-model="format" name="format">
          <option v-for="name in formats" :key="name" :value="name">{{ name }}</option>
        </select>
      </label>
      <button type="submit" :disabled="submitting">
        {{ submitting ? "Submitting…" : "Submit" }}
      </button>
    </form>

    <p v-if="accepted" class="jobs__accepted">
      Submitted {{ accepted.id }} with status {{ accepted.status }}.
    </p>
    <p v-if="cancelled" class="jobs__accepted" role="status">
      Cancelled {{ cancelled.id }}. The server now reports {{ cancelled.status }}.
    </p>
    <p v-if="problem" class="jobs__problem" role="alert">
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

    <div class="jobs__controls">
      <label class="jobs__field">
        Status
        <select v-model="status" name="status" @change="applyFilter">
          <option value="">All statuses</option>
          <option v-for="name in statuses" :key="name" :value="name">{{ name }}</option>
        </select>
      </label>
      <button type="button" :disabled="loading" @click="load()">Refresh</button>
    </div>

    <p v-if="loading">Reading render jobs…</p>
    <template v-else>
      <p v-if="jobs.length === 0">
        <template v-if="status">No render job holds the status {{ status }}.</template>
        <template v-else-if="pagination.total_items > 0">
          This page holds no render job.
        </template>
        <template v-else>No render jobs yet.</template>
      </p>
      <template v-else>
        <p>
          {{ total }} render {{ total === 1 ? "job" : "jobs" }}{{ status ? ` with the status ${status}` : "" }}.
        </p>
        <table class="jobs__table">
          <thead>
            <tr>
              <th scope="col">Job</th>
              <th scope="col">Status</th>
              <th scope="col">Format</th>
              <th scope="col">Created</th>
              <th scope="col">Output</th>
              <th scope="col">Action</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="job in jobs" :key="job.id">
              <td>
                <RouterLink :to="jobPath(job)">{{ job.id }}</RouterLink>
              </td>
              <td>{{ job.status }}</td>
              <td>{{ job.output?.format ?? "pdf" }}</td>
              <td>{{ job.created_at }}</td>
              <td>
                <a
                  v-if="job.status === 'completed' || job.output_url"
                  :href="downloadUrl(job)"
                  :download="outputName(job)"
                >
                  Download
                </a>
                <span v-else>None yet</span>
              </td>
              <td>
                <button
                  v-if="canCancel(job)"
                  type="button"
                  :disabled="cancelling === job.id"
                  @click="cancel(job)"
                >
                  {{ cancelling === job.id ? "Cancelling…" : "Cancel" }}
                </button>
                <span v-else>—</span>
              </td>
            </tr>
          </tbody>
        </table>

        <div v-if="pagination.total_pages > 1" class="jobs__pager">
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
import { onBeforeUnmount, onMounted, ref } from "vue";

import { request, url } from "../api/client.js";

// A pending job reads the current page again one second after each answer.
const POLL_MS = 1000;

// API Spec §8.7 rule 3: the formats the server renders.
const formats = ["pdf", "postscript"];

// API Spec §8.7: the statuses a render job holds, which `status` filters on.
const statuses = ["queued", "processing", "completed", "failed", "cancelled"];

// A job the lifecycle still lets reach `cancelled`; a finished one is the
// `409` the cancel operation publishes rather than a button on this screen.
const cancellable = new Set(["queued", "processing"]);

const jobs = ref([]);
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
const submitting = ref(false);
const cancelling = ref(null);
const problem = ref(null);
const accepted = ref(null);
const cancelled = ref(null);
const status = ref("");
const templateId = ref("");
const format = ref(formats[0]);
let pollTimer = null;
let readSeq = 0;
let active = true;

/** Stop the automatic read this screen scheduled, if any. */
function clearPoll() {
  if (pollTimer !== null) {
    clearTimeout(pollTimer);
    pollTimer = null;
  }
}

/**
 * Read the current page again after one interval while it holds a pending job.
 * A page with no queued or processing job stops without another request.
 */
function schedulePoll() {
  clearPoll();
  if (!active || !jobs.value.some(canCancel)) {
    return;
  }
  const seq = readSeq;
  pollTimer = setTimeout(() => {
    pollTimer = null;
    if (seq === readSeq) {
      load(pagination.value.page, { quiet: true });
    }
  }, POLL_MS);
}

/**
 * Keep what one page of the §6.2 envelope says, so the pager and the counts on
 * screen describe the answer the server gave rather than the rows in hand.
 */
function apply(answer) {
  jobs.value = answer.data;
  total.value = answer.pagination.total_items;
  pagination.value = answer.pagination;
}

/** Read one page of the jobs the filter names (API §6.1 and §8.7). */
function read(page) {
  return request("/render-jobs", {
    query: { page, status: status.value || undefined },
  });
}

/**
 * Read one page, newest first as the server orders them.
 *
 * A page that came back empty while earlier pages have jobs is a page the list
 * has outgrown — a cancel that removed its last row, most often — so the screen
 * steps back one page instead of reporting an empty catalog.
 */
async function readPage(page) {
  const answer = await read(page);
  if (answer.data.length === 0 && answer.pagination.has_previous) {
    return read(answer.pagination.page - 1);
  }
  return answer;
}

/**
 * Read one page and, while it holds a pending job, schedule the next read.
 * An automatic read keeps the table on screen rather than showing the reading
 * line; a refused read stops the automatic reads and shows the server reason.
 */
async function load(page = pagination.value.page, { quiet = false } = {}) {
  clearPoll();
  const seq = ++readSeq;
  if (!quiet) {
    loading.value = true;
    problem.value = null;
  }
  try {
    const answer = await readPage(page);
    if (seq !== readSeq) {
      return;
    }
    problem.value = null;
    apply(answer);
    schedulePoll();
  } catch (error) {
    if (seq === readSeq) {
      clearPoll();
      problem.value = error;
    }
  } finally {
    if (seq === readSeq && !quiet) {
      loading.value = false;
    }
  }
}

/** Read page one of the status the filter names. */
function applyFilter() {
  accepted.value = null;
  cancelled.value = null;
  load(1);
}

/**
 * Submit one job for the template and output format the form names, then read
 * page one, where the server lists it, so the row shown is the one it stored.
 */
async function submit() {
  const template = templateId.value.trim();
  if (!template) {
    return;
  }
  submitting.value = true;
  problem.value = null;
  accepted.value = null;
  cancelled.value = null;
  try {
    accepted.value = await request("/render-jobs", {
      method: "POST",
      body: { template_id: template, output: { format: format.value } },
    });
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

/** The per-job page for this row's render job. */
function jobPath(job) {
  return { name: "render-job", params: { job_id: job.id } };
}

/**
 * Cancel a pending job (API §8.7), then read the page again so the
 * status on screen is the one the server recorded rather than an assumption
 * about the cancel having taken effect.
 */
async function cancel(job) {
  clearPoll();
  readSeq += 1;
  cancelling.value = job.id;
  problem.value = null;
  accepted.value = null;
  cancelled.value = null;
  try {
    cancelled.value = await request(`/render-jobs/${encodeURIComponent(job.id)}`, {
      method: "DELETE",
    });
    await load();
  } catch (error) {
    problem.value = error;
  } finally {
    cancelling.value = null;
    schedulePoll();
  }
}

/**
 * The address a job's file is served from. Use the `output_url` the resource
 * published when it gave one, else the operation API Spec §8.7 publishes for a
 * completed job's output. The backend does not publish `output_url` yet.
 */
function downloadUrl(job) {
  return url(job.output_url ?? `/render-jobs/${job.id}/output`);
}

/**
 * The file name a download saves under: the opaque job id and its format's
 * usual extension.
 */
function outputName(job) {
  const extension = job.output?.format === "postscript" ? "ps" : "pdf";
  return `${job.id}.${extension}`;
}

onMounted(load);

onBeforeUnmount(() => {
  active = false;
  readSeq += 1;
  clearPoll();
});
</script>

<style scoped>
.jobs__form {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin: 1.5rem 0;
}

.jobs__form h2 {
  flex-basis: 100%;
  margin: 0;
  font-size: 1rem;
}

.jobs__field {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.jobs__controls {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin: 1.5rem 0 1rem;
}

.jobs__problem {
  border-left: 3px solid #a33;
  padding-left: 0.75rem;
}

.jobs__table {
  border-collapse: collapse;
  margin-bottom: 1rem;
}

.jobs__table th,
.jobs__table td {
  text-align: left;
  padding: 0.35rem 1rem 0.35rem 0;
  border-bottom: 1px solid #d8d8d3;
  vertical-align: top;
}

.jobs__pager {
  display: flex;
  gap: 1rem;
  align-items: center;
  margin-bottom: 1rem;
}
</style>
