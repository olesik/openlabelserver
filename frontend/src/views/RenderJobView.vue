<template>
  <section class="render-job">
    <h1>Render job</h1>
    <p>
      One render job (API Spec §8.7). The screen reads the job the server stored
      and shows the status and output it last recorded; press Refresh to read it
      again.
    </p>
    <p class="render-job__back"><RouterLink to="/jobs">Back to jobs</RouterLink></p>

    <div class="render-job__controls">
      <button type="button" :disabled="loading" @click="load()">Refresh</button>
    </div>

    <p v-if="problem" class="render-job__problem" role="alert">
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
    <p v-if="cancelled" class="render-job__cancelled" role="status">
      Cancelled {{ cancelled.id }}. The server now reports {{ cancelled.status }}.
    </p>

    <p v-if="loading">Reading the render job…</p>
    <template v-else-if="job">
      <dl class="render-job__fields">
        <dt>Job id</dt>
        <dd>{{ job.id }}</dd>
        <dt>Status</dt>
        <dd>{{ job.status ?? "—" }}</dd>
        <dt>Progress</dt>
        <dd>{{ progressOf(job) }}</dd>
        <dt>Template</dt>
        <dd>{{ job.template_id ?? "—" }}</dd>
        <dt>Stock</dt>
        <dd>{{ job.stock_id ?? "—" }}</dd>
        <dt>Output format</dt>
        <dd>{{ job.output?.format ?? "—" }}</dd>
        <dt>DPI</dt>
        <dd>{{ job.output?.dpi ?? "—" }}</dd>
        <dt>Created</dt>
        <dd>{{ job.created_at ?? "—" }}</dd>
        <dt>Updated</dt>
        <dd>{{ job.updated_at ?? "—" }}</dd>
        <dt>Completed</dt>
        <dd>{{ job.completed_at ?? "—" }}</dd>
        <dt>Failure</dt>
        <dd>{{ failureOf(job) }}</dd>
        <dt>Output SHA-256</dt>
        <dd>{{ job.output_sha256 ?? "—" }}</dd>
        <dt>Output</dt>
        <dd>
          <a
            v-if="hasOutput(job)"
            :href="downloadUrl(job)"
            :download="outputName(job)"
          >
            Download
          </a>
          <span v-else>None yet</span>
        </dd>
      </dl>
      <button v-if="canCancel(job)" type="button" :disabled="cancelling" @click="cancel(job)">
        {{ cancelling ? "Cancelling…" : "Cancel" }}
      </button>
    </template>
  </section>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useRoute } from "vue-router";

import { request, url } from "../api/client.js";

// API Spec §8.7: a render job reaches cancelled only from queued or processing;
// a finished job is the 409 the cancel operation publishes.
const cancellable = new Set(["queued", "processing"]);

const route = useRoute();
const jobId = computed(() => String(route.params.job_id ?? ""));
const job = ref(null);
const loading = ref(false);
const cancelling = ref(false);
const problem = ref(null);
const cancelled = ref(null);
let readSeq = 0;

/**
 * Read the job with `GET /v1/render-jobs/{job_id}` (API §8.7). The request
 * counter keeps an older answer from replacing a newer read or a cancel.
 */
async function load() {
  const seq = ++readSeq;
  loading.value = true;
  cancelling.value = false;
  problem.value = null;
  cancelled.value = null;
  try {
    const answer = await request(`/render-jobs/${encodeURIComponent(jobId.value)}`);
    if (seq === readSeq) {
      job.value = answer;
    }
  } catch (error) {
    if (seq === readSeq) {
      problem.value = error;
      job.value = null;
    }
  } finally {
    if (seq === readSeq) {
      loading.value = false;
    }
  }
}

function canCancel(target) {
  return cancellable.has(target.status);
}

/**
 * Cancel a pending job through `DELETE /v1/render-jobs/{job_id}` (API §8.7)
 * and show the job the server answers with.
 */
async function cancel(target) {
  const seq = ++readSeq;
  cancelling.value = true;
  problem.value = null;
  cancelled.value = null;
  try {
    const answer = await request(`/render-jobs/${encodeURIComponent(target.id)}`, {
      method: "DELETE",
    });
    if (seq === readSeq) {
      job.value = answer;
      cancelled.value = answer;
    }
  } catch (error) {
    if (seq === readSeq) {
      problem.value = error;
    }
  } finally {
    if (seq === readSeq) {
      cancelling.value = false;
    }
  }
}

/** The progress a job states as a percentage, or a dash when it states none. */
function progressOf(target) {
  return typeof target.progress === "number" ? `${target.progress}%` : "—";
}

/** The §5.5 error a failed job carries, in the server's own words. */
function failureOf(target) {
  const error = target.error;
  if (!error) {
    return "—";
  }
  return [error.message, error.detail].filter(Boolean).join(" ") || error.type || "—";
}

function hasOutput(target) {
  return target.status === "completed" || Boolean(target.output_url);
}

/** The address the file is served from: the published `output_url`, else §8.7's operation. */
function downloadUrl(target) {
  return url(target.output_url ?? `/render-jobs/${encodeURIComponent(target.id)}/output`);
}

/** The file name a download saves under: the opaque job id and its format's extension. */
function outputName(target) {
  const extension = target.output?.format === "postscript" ? "ps" : "pdf";
  return `${target.id}.${extension}`;
}

watch(jobId, load, { immediate: true });

onBeforeUnmount(() => {
  readSeq += 1;
});
</script>

<style scoped>
.render-job__back {
  margin: 0 0 1rem;
}

.render-job__controls {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin: 1.5rem 0 1rem;
}

.render-job__problem {
  border-left: 3px solid #a33;
  padding-left: 0.75rem;
}

.render-job__cancelled {
  border-left: 3px solid #2f7a3f;
  padding-left: 0.75rem;
}

.render-job__fields {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 0.35rem 1rem;
  margin: 0 0 1rem;
}

.render-job__fields dt {
  font-weight: 600;
}

.render-job__fields dd {
  margin: 0;
}
</style>
