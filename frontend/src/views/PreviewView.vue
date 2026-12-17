<template>
  <section class="preview">
    <h1>Preview</h1>
    <p>
      A preview is a render job. The API publishes no preview operation, so this
      screen submits one (API Spec §8.7), reads the job until it finishes and
      shows the file the server rendered.
    </p>

    <form class="preview__form" @submit.prevent="render">
      <label class="preview__field">
        Template ID
        <input
          v-model="templateId"
          name="template_id"
          required
          pattern="[a-zA-Z0-9_\-]+"
        />
      </label>
      <label class="preview__field">
        Output format
        <select v-model="format" name="format">
          <option v-for="name in formats" :key="name" :value="name">{{ name }}</option>
        </select>
      </label>
      <button type="submit" :disabled="busy">{{ busy ? "Rendering…" : "Render" }}</button>
    </form>

    <p v-if="problem" class="preview__problem" role="alert">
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

    <p v-if="job" class="preview__status">{{ statusLine }}</p>

    <p
      v-if="job?.status === 'failed' || job?.status === 'cancelled'"
      class="preview__problem"
      role="alert"
    >
      {{ failure }}
    </p>

    <template v-if="objectUrl && fileType === 'application/pdf'">
      <iframe class="preview__frame" :src="objectUrl" :title="`Rendered ${fileName}`"></iframe>
      <p><a :href="objectUrl" :download="fileName">Download {{ fileName }}</a></p>
    </template>
    <p v-else-if="objectUrl" class="preview__file">
      The server rendered {{ fileType }}, which a browser does not display.
      <a :href="objectUrl" :download="fileName">Download {{ fileName }}</a>
    </p>
  </section>
</template>

<script setup>
import { computed, onBeforeUnmount, ref } from "vue";

import { request, requestFile } from "../api/client.js";

// API Spec §8.7 rule 3: the formats the server renders.
const formats = ["pdf", "postscript"];

// A job the server runs finishes long before this; the screen stops polling so
// a job it cannot observe leaves a reason on screen instead of spinning.
const POLL_MS = 500;
const POLL_LIMIT = 120;

const templateId = ref("");
const format = ref(formats[0]);
const busy = ref(false);
const problem = ref(null);
const job = ref(null);
const objectUrl = ref(null);
const fileType = ref(null);

let timer = null;
let wake = null;
let run = 0;

const jobFormat = computed(() => job.value?.output?.format ?? format.value);

const fileName = computed(() => {
  if (!job.value) {
    return "";
  }
  return `${job.value.id}.${jobFormat.value === "postscript" ? "ps" : "pdf"}`;
});

const statusLine = computed(() => `Job ${job.value?.id} is ${job.value?.status}.`);

/** The §5.5 error a job that ended carries, in the server's own words. */
const failure = computed(() => {
  const error = job.value?.error;
  if (!error) {
    return `The job ended ${job.value?.status}.`;
  }
  return [`The job ended ${job.value.status}:`, error.message, error.detail]
    .filter(Boolean)
    .join(" ");
});

/**
 * Clear the polling this screen started, and let the loop it is waiting in see
 * that it was cancelled.
 */
function stopPolling() {
  if (timer) {
    clearTimeout(timer);
    timer = null;
  }
  if (wake) {
    const resume = wake;
    wake = null;
    resume();
  }
}

/** Release the file this screen showed, so the browser can drop it. */
function release() {
  if (objectUrl.value) {
    URL.revokeObjectURL(objectUrl.value);
    objectUrl.value = null;
  }
  fileType.value = null;
}

/** Wait one poll interval, or wake early when the screen stops waiting. */
function pause() {
  return new Promise((resolve) => {
    wake = resolve;
    timer = setTimeout(() => {
      timer = null;
      wake = null;
      resolve();
    }, POLL_MS);
  });
}

/** The address a completed job's file is served from (API Spec §8.7). */
function outputPath(finished) {
  return finished.output_url ?? `/render-jobs/${finished.id}/output`;
}

/** Ask for the file the completed job rendered and show it. */
async function show(mine) {
  const { blob, type } = await requestFile(outputPath(job.value));
  if (mine !== run) {
    return;
  }
  fileType.value = type;
  objectUrl.value = URL.createObjectURL(blob);
}

/**
 * Follow the job the submission answered until it finishes, one read per poll
 * interval. A job that ends failed or cancelled has nothing to show.
 */
async function follow(mine) {
  for (let attempt = 0; attempt <= POLL_LIMIT; attempt += 1) {
    if (mine !== run) {
      return;
    }
    const status = job.value.status;
    if (status === "completed") {
      await show(mine);
      return;
    }
    if (status === "failed" || status === "cancelled") {
      return;
    }
    if (attempt === POLL_LIMIT) {
      problem.value = new Error(
        `The job is still ${status} after a minute. The Jobs screen shows it.`,
      );
      return;
    }
    await pause();
    if (mine !== run) {
      return;
    }
    job.value = await request(`/render-jobs/${job.value.id}`);
  }
}

/**
 * Submit one render job for the template and output format the form names, then
 * follow it until the server has a file to show.
 */
async function render() {
  const template = templateId.value.trim();
  if (!template) {
    return;
  }
  const mine = (run += 1);
  stopPolling();
  release();
  problem.value = null;
  job.value = null;
  busy.value = true;
  try {
    job.value = await request("/render-jobs", {
      method: "POST",
      body: { template_id: template, output: { format: format.value } },
    });
    await follow(mine);
  } catch (error) {
    if (mine === run) {
      problem.value = error;
    }
  } finally {
    if (mine === run) {
      busy.value = false;
    }
  }
}

onBeforeUnmount(() => {
  run += 1;
  stopPolling();
  release();
});
</script>

<style scoped>
.preview__form {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin: 1.5rem 0;
}

.preview__field {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.preview__problem {
  border-left: 3px solid #a33;
  padding-left: 0.75rem;
}

.preview__frame {
  width: 100%;
  max-width: 48rem;
  height: 36rem;
  border: 1px solid #d8d8d3;
  background: #fff;
}
</style>
