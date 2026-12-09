<template>
  <section class="jobs">
    <h1>Jobs</h1>
    <p>
      The render jobs the server holds. Each status is the one the server last
      recorded; press Refresh to read it again.
    </p>

    <form class="jobs__form" @submit.prevent="submit">
      <h2>Submit a render job</h2>
      <label class="jobs__field">
        Template ID
        <input
          v-model="templateId"
          name="template_id"
          required
          pattern="[a-zA-Z0-9_-]+"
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

    <p v-if="loading">Reading render jobs…</p>
    <template v-else>
      <p v-if="jobs.length === 0">No render jobs yet.</p>
      <template v-else>
        <p>{{ total }} render {{ total === 1 ? "job" : "jobs" }}.</p>
        <table class="jobs__table">
          <thead>
            <tr>
              <th scope="col">Job</th>
              <th scope="col">Status</th>
              <th scope="col">Format</th>
              <th scope="col">Created</th>
              <th scope="col">Output</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="job in jobs" :key="job.id">
              <td>{{ job.id }}</td>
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
            </tr>
          </tbody>
        </table>
      </template>
    </template>

    <button type="button" :disabled="loading" @click="load">Refresh</button>
  </section>
</template>

<script setup>
import { onMounted, ref } from "vue";

import { request, url } from "../api/client.js";

// API Spec §8.7 rule 3: the formats the server renders.
const formats = ["pdf", "postscript"];

const jobs = ref([]);
const total = ref(0);
const loading = ref(false);
const submitting = ref(false);
const problem = ref(null);
const accepted = ref(null);
const templateId = ref("");
const format = ref(formats[0]);

/**
 * Read the jobs the server lists, newest first as the server orders them.
 */
async function load() {
  loading.value = true;
  problem.value = null;
  try {
    const page = await request("/render-jobs");
    jobs.value = page.data;
    total.value = page.pagination.total_items;
  } catch (error) {
    problem.value = error;
  } finally {
    loading.value = false;
  }
}

/**
 * Submit one job for the template and output format the form names, then read
 * the list again, so the row shown is the one the server stored.
 */
async function submit() {
  const template = templateId.value.trim();
  if (!template) {
    return;
  }
  submitting.value = true;
  problem.value = null;
  accepted.value = null;
  try {
    accepted.value = await request("/render-jobs", {
      method: "POST",
      body: { template_id: template, output: { format: format.value } },
    });
    await load();
  } catch (error) {
    problem.value = error;
  } finally {
    submitting.value = false;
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
</style>
