<template>
  <section class="calibrations">
    <h1>Calibration wizard</h1>
    <p>
      The printer calibration profiles the server stores, one page at a time, as the
      CalibrationSpec documents API §8.5 serves. Each profile corrects one printer's
      offset, scale and rotation before a print job is submitted.
    </p>

    <!-- API §8.5 publishes the `printer_id` filter for the calibrations collection,
         matching the profile's `printer.identifier`. -->
    <form class="calibrations__controls" @submit.prevent="find">
      <label>
        Printer identifier
        <input v-model="filter" name="calibration_printer_id" />
      </label>
      <button type="submit" :disabled="loading">Find</button>
      <button type="button" :disabled="loading" @click="load()">Refresh</button>
    </form>

    <p v-if="done" class="calibrations__done" role="status">{{ done }}</p>

    <p v-if="problem" class="calibrations__problem" role="alert">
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

    <p v-if="loading">Reading calibration profiles…</p>
    <template v-else>
      <p v-if="calibrations.length === 0">
        <template v-if="filter.trim()">
          No calibration profile matches the printer {{ filter.trim() }}.
        </template>
        <template v-else-if="pagination.total_items > 0">
          This page holds no calibration profile.
        </template>
        <template v-else>
          No calibration profiles yet. Start the calibration wizard to store one.
        </template>
      </p>
      <template v-else>
        <p>
          {{ pagination.total_items }}
          {{ pagination.total_items === 1 ? "calibration profile" : "calibration profiles" }}.
        </p>
        <table class="calibrations__table">
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">ID</th>
              <th scope="col">Printer</th>
              <th scope="col">Target</th>
              <th scope="col">Offset</th>
              <th scope="col">Scale</th>
              <th scope="col">Rotation</th>
              <th scope="col">Scope</th>
              <th scope="col">Enabled</th>
              <th scope="col">Updated</th>
              <th scope="col">Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="profile in calibrations" :key="profile.id">
              <td>{{ nameOf(profile) }}</td>
              <td>{{ profile.id }}</td>
              <td>{{ printerOf(profile) }}</td>
              <td>{{ targetOf(profile) }}</td>
              <td>{{ offsetOf(profile) }}</td>
              <td>{{ scaleOf(profile) }}</td>
              <td>{{ rotationOf(profile) }}</td>
              <td>{{ scopeOf(profile) }}</td>
              <td>{{ enabledOf(profile) }}</td>
              <td>{{ updatedOf(profile) }}</td>
              <td class="calibrations__actions">
                <!-- One task at a time: the question takes the cell's place until the
                     writer confirms the delete or cancels it. -->
                <template v-if="confirming === profile.id">
                  <span class="calibrations__confirm" role="status">
                    Delete the calibration profile {{ nameOf(profile) }}? There is no undo.
                  </span>
                  <button
                    type="button"
                    :disabled="deleting === profile.id"
                    @click="deleteProfile(profile)"
                  >
                    {{ deleting === profile.id ? "Deleting…" : "Delete it" }}
                  </button>
                  <button
                    type="button"
                    :disabled="deleting === profile.id"
                    @click="confirming = null"
                  >
                    Cancel
                  </button>
                </template>
                <template v-else>
                  <button type="button" @click="edit(profile)">Change</button>
                  <button type="button" @click="startReplace(profile)">Replace</button>
                  <button type="button" @click="askDelete(profile)">Delete</button>
                </template>
              </td>
            </tr>
          </tbody>
        </table>

        <div v-if="pagination.total_pages > 1" class="calibrations__pager">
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

    <!-- API §8.5's `CalibrationPatch` updates metadata and `enabled` only, so the
         change form leaves the printer, target and transform as they are. -->
    <form v-if="editing" class="calibrations__panel calibrations__change" @submit.prevent="change">
      <h2>Change the calibration profile {{ editing.id }}</h2>
      <p class="calibrations__hint">
        A patch changes the name, description and enabled flag (CalibrationPatch, API
        §8.5), so the printer, target and transform stay as they are.
      </p>
      <label class="calibrations__field">
        Name
        <input v-model="changeValues.name" name="change_name" required />
      </label>
      <label class="calibrations__field">
        Description
        <input v-model="changeValues.description" name="change_description" />
      </label>
      <label class="calibrations__field calibrations__check">
        <input v-model="changeValues.enabled" name="change_enabled" type="checkbox" />
        Enabled
      </label>
      <div class="calibrations__buttons">
        <button type="submit" :disabled="changing">
          {{ changing ? "Saving…" : "Save" }}
        </button>
        <button type="button" :disabled="changing" @click="editing = null">Cancel</button>
      </div>
      <p v-if="changeNote" class="calibrations__note calibrations__change-note" role="alert">
        {{ changeNote }}
      </p>
    </form>

    <p v-if="!wizardOpen && !editing" class="calibrations__start">
      <button type="button" @click="startWizard">Start the calibration wizard</button>
    </p>

    <!-- The wizard walks CalibrationSpec §6 in four steps: printer and optional
         target, transform, profile metadata, then a full document review. It stores
         with POST /v1/calibrations or replaces with PUT under the profile's own id. -->
    <form v-if="wizardOpen" class="calibrations__panel calibrations__wizard" @submit.prevent="advance">
      <h2>
        {{ replacing ? `Replace the calibration profile ${replacing.id}` : "New calibration profile" }}
      </h2>
      <p class="calibrations__step" role="status">
        Step {{ step }} of 4 — {{ stepTitle }}
      </p>

      <template v-if="step === 1">
        <p class="calibrations__hint">
          Choose a stored printer to fill its identifier, model and connection, or type
          the printer fields. CalibrationSpec §6.2 requires a printer identifier. The
          target is optional; without one the profile applies to every job on the
          printer (§6.3, §8).
        </p>
        <p v-if="choicesLoading" class="calibrations__hint" role="status">
          Reading the stored printers and stocks…
        </p>
        <p v-if="choicesProblem" class="calibrations__hint" role="status">
          {{ choicesProblem }}
        </p>
        <label v-if="printers.length" class="calibrations__field">
          Stored printer (optional)
          <select v-model="printerChoice" name="calibration_printer_choice" @change="choosePrinter">
            <option value="">Type the printer fields</option>
            <option v-for="printer in printers" :key="idOf(printer)" :value="idOf(printer)">
              {{ printer.name ?? idOf(printer) }} ({{ idOf(printer) }})
            </option>
          </select>
        </label>
        <label class="calibrations__field">
          Printer identifier
          <input v-model="values.printer_identifier" name="printer_identifier" />
        </label>
        <label class="calibrations__field">
          Make
          <input v-model="values.printer_make" name="printer_make" />
        </label>
        <label class="calibrations__field">
          Model
          <input v-model="values.printer_model" name="printer_model" />
        </label>
        <label class="calibrations__field">
          Connection
          <select v-model="values.printer_connection" name="printer_connection">
            <option value="">Default</option>
            <option v-for="connection in CALIBRATION_CONNECTIONS" :key="connection" :value="connection">
              {{ connection }}
            </option>
          </select>
        </label>
        <label class="calibrations__field">
          Driver
          <input v-model="values.printer_driver" name="printer_driver" />
        </label>
        <label v-if="stocks.length" class="calibrations__field">
          Stored stock (optional)
          <select v-model="stockChoice" name="calibration_stock_choice" @change="chooseStock">
            <option value="">Type or pick a stock</option>
            <option v-for="stock in stocks" :key="stock.id" :value="stock.id">
              {{ stockNameOf(stock) }} ({{ stock.id }})
            </option>
          </select>
        </label>
        <label class="calibrations__field">
          Target stock ID
          <input v-model="values.target_stock_id" name="target_stock_id" />
        </label>
        <label class="calibrations__field">
          Target page format
          <select v-model="values.target_page_format" name="target_page_format">
            <option value="">Default</option>
            <option v-for="format in CALIBRATION_TARGET_FORMATS" :key="format" :value="format">
              {{ format }}
            </option>
          </select>
        </label>
        <label class="calibrations__field">
          Media type
          <input v-model="values.target_media_type" name="target_media_type" />
        </label>
      </template>

      <template v-else-if="step === 2">
        <p class="calibrations__hint">
          Enter the correction applied to the output, not the printed error (§6.4.1):
          when content prints too far right, the horizontal offset is negative. Scale
          is either one uniform factor or separate X and Y factors (§6.4.2), never both.
        </p>
        <label class="calibrations__field">
          Scope
          <select v-model="values.scope" name="scope">
            <option v-for="option in CALIBRATION_SCOPES" :key="option" :value="option">
              {{ option }}
            </option>
          </select>
        </label>
        <label class="calibrations__field">
          Offset X (mm)
          <input v-model="values.offset_x" name="offset_x" type="number" step="any" />
        </label>
        <label class="calibrations__field">
          Offset Y (mm)
          <input v-model="values.offset_y" name="offset_y" type="number" step="any" />
        </label>
        <label class="calibrations__field">
          Scale mode
          <select v-model="values.scale_mode" name="scale_mode">
            <option value="">Default (no scaling)</option>
            <option value="uniform">Uniform scale</option>
            <option value="separate">Separate X and Y scale</option>
          </select>
        </label>
        <label v-if="values.scale_mode === 'uniform'" class="calibrations__field">
          Uniform scale
          <input v-model="values.scale_uniform" name="scale_uniform" type="number" step="any" />
        </label>
        <template v-if="values.scale_mode === 'separate'">
          <label class="calibrations__field">
            Horizontal scale (x)
            <input v-model="values.scale_x" name="scale_x" type="number" step="any" />
          </label>
          <label class="calibrations__field">
            Vertical scale (y)
            <input v-model="values.scale_y" name="scale_y" type="number" step="any" />
          </label>
        </template>
        <label class="calibrations__field">
          Rotation angle (degrees clockwise)
          <input v-model="values.rotation_angle" name="rotation_angle" type="number" step="any" />
        </label>
        <label class="calibrations__field">
          Rotation origin X (mm, optional)
          <input v-model="values.origin_x" name="origin_x" type="number" step="any" />
        </label>
        <label class="calibrations__field">
          Rotation origin Y (mm, optional)
          <input v-model="values.origin_y" name="origin_y" type="number" step="any" />
        </label>
      </template>

      <template v-else-if="step === 3">
        <p class="calibrations__hint">
          CalibrationSpec §6.1 names the profile. The id is the catalog id (§9.3), and
          an optional field left empty is left out of the document.
        </p>
        <label v-if="!replacing" class="calibrations__field">
          ID
          <input v-model="values.id" name="calibration_id" />
        </label>
        <p v-else class="calibrations__field">
          ID
          <strong>{{ replacing.id }}</strong>
        </p>
        <label class="calibrations__field">
          Name
          <input v-model="values.name" name="calibration_name" />
        </label>
        <label class="calibrations__field">
          Description
          <input v-model="values.description" name="calibration_description" />
        </label>
        <label class="calibrations__field">
          Tags, separated by commas
          <input v-model="values.tags" name="calibration_tags" />
        </label>
        <label class="calibrations__field">
          Calibrated by
          <input v-model="values.calibrated_by" name="calibration_calibrated_by" />
        </label>
        <label class="calibrations__field">
          Calibration method
          <select v-model="values.method" name="calibration_method">
            <option value="">Default</option>
            <option v-for="method in CALIBRATION_METHODS" :key="method" :value="method">
              {{ method }}
            </option>
          </select>
        </label>
        <label class="calibrations__field calibrations__check">
          <input v-model="values.enabled" name="calibration_enabled" type="checkbox" />
          Enabled
        </label>
      </template>

      <template v-else>
        <p class="calibrations__hint">
          Check the whole CalibrationSpec document before it is sent. The server
          validates it against the published schema before it stores or replaces the
          profile (API §8.5).
        </p>
        <p v-if="review.note" class="calibrations__note" role="alert">{{ review.note }}</p>
        <pre v-else class="calibrations__preview">{{ previewJson }}</pre>
        <div v-if="review.warnings?.length" class="calibrations__warnings">
          <p>Recommended ranges (§9.6) — these do not block storing the profile:</p>
          <ul>
            <li v-for="warning in review.warnings" :key="warning">{{ warning }}</li>
          </ul>
        </div>
      </template>

      <div class="calibrations__buttons">
        <button v-if="step > 1" type="button" :disabled="saving" @click="back">Back</button>
        <button v-if="step < 4" type="submit" :disabled="saving">
          {{ step === 3 ? "Review" : "Next" }}
        </button>
        <button v-else type="submit" :disabled="saving">
          {{
            saving
              ? replacing
                ? "Replacing…"
                : "Storing…"
              : replacing
                ? "Replace profile"
                : "Store profile"
          }}
        </button>
        <button type="button" :disabled="saving" @click="closeWizard">Cancel</button>
      </div>
      <p v-if="wizardNote" class="calibrations__note" role="alert">{{ wizardNote }}</p>
    </form>
  </section>
</template>

<script setup>
import { computed, onMounted, ref } from "vue";

import { request } from "../api/client.js";
import {
  CALIBRATION_CONNECTIONS,
  CALIBRATION_METHODS,
  CALIBRATION_SCOPES,
  CALIBRATION_TARGET_FORMATS,
  readCalibration,
  readCalibrationMetadata,
  readCalibrationChange,
  readCalibrationPrinter,
  readCalibrationReplace,
  readCalibrationTarget,
  readCalibrationTransform,
} from "../calibration.js";

const STEP_TITLES = [
  "Printer and target",
  "Correction transform",
  "Profile details",
  "Review",
];

const calibrations = ref([]);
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
const filter = ref("");
const confirming = ref(null);
const deleting = ref(null);
const done = ref(null);

// The profile the change form edits, the values it holds, and what its last
// attempt said.
const editing = ref(null);
const changeValues = ref({ name: "", description: "", enabled: true });
const changing = ref(false);
const changeNote = ref(null);

// The four-step wizard, the profile it replaces when it replaces one, and the
// printers and stocks it offers as choices.
const wizardOpen = ref(false);
const step = ref(1);
const values = ref(emptyCalibrationValues());
const replacing = ref(null);
const wizardNote = ref(null);
const saving = ref(false);
const printers = ref([]);
const stocks = ref([]);
const choicesLoaded = ref(false);
const choicesLoading = ref(false);
const choicesProblem = ref(null);
const printerChoice = ref("");
const stockChoice = ref("");

/** The values a blank calibration wizard starts from. */
function emptyCalibrationValues() {
  return {
    printer_identifier: "",
    printer_make: "",
    printer_model: "",
    printer_connection: "",
    printer_driver: "",
    target_stock_id: "",
    target_page_format: "",
    target_media_type: "",
    scope: "page",
    offset_x: "0",
    offset_y: "0",
    scale_mode: "",
    scale_uniform: "1",
    scale_x: "1",
    scale_y: "1",
    rotation_angle: "0",
    origin_x: "",
    origin_y: "",
    id: "",
    name: "",
    description: "",
    tags: "",
    calibrated_by: "openlabelserver-calibration-wizard",
    method: "wizard",
    enabled: true,
  };
}

/** One document value as the text its field holds. */
function textOf(value) {
  return value === undefined || value === null ? "" : String(value);
}

/** The wizard values of one stored profile's whole document, for a replacement. */
function calibrationValuesOf(profile) {
  const document = profile.document ?? {};
  const metadata = document.metadata ?? {};
  const printer = document.printer ?? {};
  const target = document.target ?? {};
  const transform = document.transform ?? {};
  const offset = transform.offset ?? {};
  const scale = transform.scale ?? {};
  const rotation = transform.rotation ?? {};
  const origin = rotation.origin ?? {};
  let scaleMode = "";
  if (typeof scale.uniform === "number") {
    scaleMode = "uniform";
  } else if (typeof scale.x === "number" || typeof scale.y === "number") {
    scaleMode = "separate";
  }
  return {
    printer_identifier: textOf(printer.identifier),
    printer_make: textOf(printer.make),
    printer_model: textOf(printer.model),
    printer_connection: textOf(printer.connection),
    printer_driver: textOf(printer.driver),
    target_stock_id: textOf(target.stock_id),
    target_page_format: textOf(target.page_format),
    target_media_type: textOf(target.media_type),
    scope: textOf(document.scope ?? "page"),
    offset_x: textOf(offset.x ?? 0),
    offset_y: textOf(offset.y ?? 0),
    scale_mode: scaleMode,
    scale_uniform: textOf(scale.uniform ?? 1),
    scale_x: textOf(scale.x ?? 1),
    scale_y: textOf(scale.y ?? 1),
    rotation_angle: textOf(rotation.angle ?? 0),
    origin_x: textOf(origin.x),
    origin_y: textOf(origin.y),
    id: profile.id,
    name: textOf(metadata.name),
    description: textOf(metadata.description),
    tags: Array.isArray(metadata.tags) ? metadata.tags.join(", ") : "",
    calibrated_by: textOf(metadata.calibrated_by),
    method: textOf(metadata.calibration_method),
    enabled: document.enabled !== false,
  };
}

/** The prior metadata of a replacement, or null for a new profile. */
function priorMetadata() {
  const profile = replacing.value;
  if (!profile) {
    return null;
  }
  const metadata = profile.document?.metadata ?? {};
  return { ...metadata, id: profile.id ?? metadata.id ?? "" };
}

/**
 * One page of the stored calibration profiles (API §8.5), filtered by the
 * `printer_id` query parameter OpenAPI publishes when the field holds text.
 */
function read(page) {
  return request("/calibrations", {
    query: { page, printer_id: filter.value.trim() || undefined },
  });
}

/**
 * Read one page and keep it. A page that comes back empty while an earlier page
 * holds profiles — a delete that removed its last row — steps back one page.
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
    calibrations.value = held.data;
    pagination.value = held.pagination;
  } catch (error) {
    problem.value = error;
    calibrations.value = [];
  } finally {
    loading.value = false;
  }
}

/** Read page one of the profiles the printer identifier matches. */
function find() {
  load(1);
}

/**
 * Read one page of the stored printers and stocks for the wizard's optional
 * choices. A failed read leaves the fields usable by typing values.
 */
async function loadChoices() {
  if (choicesLoaded.value || choicesLoading.value) {
    return;
  }
  choicesLoading.value = true;
  choicesProblem.value = null;
  try {
    const [printerPage, stockPage] = await Promise.all([
      request("/printers", { query: { page: 1 } }),
      request("/stocks", { query: { page: 1 } }),
    ]);
    printers.value = printerPage?.data ?? [];
    stocks.value = stockPage?.data ?? [];
    choicesLoaded.value = true;
  } catch {
    choicesProblem.value =
      "The stored printers and stocks could not be read; type the printer fields and target stock id instead.";
  } finally {
    choicesLoading.value = false;
  }
}

/** Fill the printer fields from a discovered printer the writer chose. */
function choosePrinter(event) {
  const chosen = String(event?.target?.value ?? printerChoice.value ?? "");
  const printer = printers.value.find((candidate) => idOf(candidate) === chosen);
  if (!printer) {
    return;
  }
  values.value.printer_identifier = idOf(printer) ?? "";
  if (printer.make) {
    values.value.printer_make = printer.make;
  }
  if (printer.model) {
    values.value.printer_model = printer.model;
  }
  if (printer.connection && CALIBRATION_CONNECTIONS.includes(printer.connection)) {
    values.value.printer_connection = printer.connection;
  }
  if (printer.driver) {
    values.value.printer_driver = printer.driver;
  }
}

/** Fill the target stock and its page format from a stored stock. */
function chooseStock(event) {
  const chosen = String(event?.target?.value ?? stockChoice.value ?? "");
  const stock = stocks.value.find((candidate) => candidate.id === chosen);
  if (!stock) {
    return;
  }
  values.value.target_stock_id = stock.id;
  const format = stock.document?.page?.format;
  if (format) {
    values.value.target_page_format = format;
  }
}

/** Open a fresh wizard at step one and read the optional choices. */
function startWizard() {
  confirming.value = null;
  editing.value = null;
  done.value = null;
  problem.value = null;
  replacing.value = null;
  values.value = emptyCalibrationValues();
  step.value = 1;
  wizardNote.value = null;
  wizardOpen.value = true;
  printerChoice.value = "";
  stockChoice.value = "";
  loadChoices();
}

/** Open the wizard filled with one stored profile's document, to replace it. */
function startReplace(profile) {
  confirming.value = null;
  editing.value = null;
  done.value = null;
  problem.value = null;
  replacing.value = profile;
  values.value = calibrationValuesOf(profile);
  step.value = 1;
  wizardNote.value = null;
  wizardOpen.value = true;
  printerChoice.value = "";
  stockChoice.value = "";
  loadChoices();
}

/** Close the wizard without sending anything. */
function closeWizard() {
  wizardOpen.value = false;
  step.value = 1;
  replacing.value = null;
  values.value = emptyCalibrationValues();
  wizardNote.value = null;
  printerChoice.value = "";
  stockChoice.value = "";
}

/** Step back one place in the wizard, keeping the values already typed. */
function back() {
  wizardNote.value = null;
  if (step.value > 1) {
    step.value -= 1;
  }
}

const stepTitle = computed(() => STEP_TITLES[step.value - 1] ?? "");
const review = computed(() => readCalibration(values.value, priorMetadata()));
const previewJson = computed(() =>
  review.value.document ? JSON.stringify(review.value.document, null, 2) : "",
);

/**
 * Validate the current step and move forward, or store/replace the profile from
 * the review step. Each step checks the CalibrationSpec fields it shows, so a
 * value the schema would reject is refused before anything is sent.
 */
async function advance() {
  if (saving.value) {
    return;
  }
  if (step.value === 1) {
    const printer = readCalibrationPrinter(values.value);
    if (printer.note) {
      wizardNote.value = printer.note;
      return;
    }
    const target = readCalibrationTarget(values.value);
    if (target.note) {
      wizardNote.value = target.note;
      return;
    }
    wizardNote.value = null;
    step.value = 2;
    return;
  }
  if (step.value === 2) {
    const transform = readCalibrationTransform(values.value);
    if (transform.note) {
      wizardNote.value = transform.note;
      return;
    }
    wizardNote.value = null;
    step.value = 3;
    return;
  }
  if (step.value === 3) {
    const metadata = readCalibrationMetadata(values.value, priorMetadata());
    if (metadata.note) {
      wizardNote.value = metadata.note;
      return;
    }
    wizardNote.value = null;
    step.value = 4;
    return;
  }
  await saveProfile();
}

/**
 * Store the profile through `POST /v1/calibrations` (API §8.5) or replace the
 * stored one through `PUT /v1/calibrations/{calibration_id}`, then read the page
 * again so the table is the server's answer. A refusal keeps the wizard values
 * and shows the server's problem document.
 */
async function saveProfile() {
  const read = replacing.value
    ? readCalibrationReplace(values.value, replacing.value)
    : readCalibration(values.value);
  if (read.note) {
    wizardNote.value = read.note;
    return;
  }
  saving.value = true;
  wizardNote.value = null;
  problem.value = null;
  done.value = null;
  try {
    if (replacing.value) {
      const changed = await request(`/calibrations/${encodeURIComponent(replacing.value.id)}`, {
        method: "PUT",
        body: read.document,
      });
      done.value = `Replaced the calibration profile ${nameOf(changed)} with the id ${changed.id}.`;
    } else {
      const stored = await request("/calibrations", {
        method: "POST",
        body: read.document,
      });
      done.value = `Stored the calibration profile ${nameOf(stored)} with the id ${stored.id}.`;
    }
    closeWizard();
    await load();
  } catch (error) {
    problem.value = error;
  } finally {
    saving.value = false;
  }
}

/** Fill the change form with the profile a row names. */
function edit(profile) {
  confirming.value = null;
  if (wizardOpen.value) {
    closeWizard();
  }
  editing.value = profile;
  changeValues.value = {
    name: profile.document?.metadata?.name ?? "",
    description: profile.document?.metadata?.description ?? "",
    enabled: profile.document?.enabled !== false,
  };
  changeNote.value = null;
  problem.value = null;
  done.value = null;
}

/**
 * Send the name, description and enabled flag the change form states to
 * `PATCH /v1/calibrations/{calibration_id}` (API §8.5), then read the page again
 * because a new name moves the row in a catalog sorted by name.
 */
async function change() {
  const profile = editing.value;
  const read = readCalibrationChange(changeValues.value, profile.document);
  if (read.note) {
    changeNote.value = read.note;
    return;
  }
  if (Object.keys(read.patch).length === 0) {
    done.value = `The calibration profile ${profile.id} already states these values.`;
    editing.value = null;
    return;
  }
  changing.value = true;
  changeNote.value = null;
  problem.value = null;
  done.value = null;
  try {
    const changed = await request(`/calibrations/${encodeURIComponent(profile.id)}`, {
      method: "PATCH",
      body: read.patch,
    });
    done.value = `Changed the calibration profile ${nameOf(changed)} with the id ${changed.id}.`;
    editing.value = null;
    await load();
  } catch (error) {
    problem.value = error;
  } finally {
    changing.value = false;
  }
}

/** Ask before the delete, because the catalog has no undo for a removed profile. */
function askDelete(profile) {
  confirming.value = profile.id;
  editing.value = null;
  if (wizardOpen.value) {
    closeWizard();
  }
  done.value = null;
  problem.value = null;
}

/**
 * Delete the profile a row names through `DELETE /v1/calibrations/{calibration_id}`
 * (API §8.5), then read the page again so the table is the server's answer.
 */
async function deleteProfile(profile) {
  deleting.value = profile.id;
  problem.value = null;
  done.value = null;
  try {
    await request(`/calibrations/${encodeURIComponent(profile.id)}`, { method: "DELETE" });
    done.value = `Deleted the calibration profile ${nameOf(profile)} with the id ${profile.id}.`;
    await load();
  } catch (error) {
    problem.value = error;
  } finally {
    deleting.value = null;
    confirming.value = null;
  }
}

/** The name the profile states, or its id when it states none. */
const nameOf = (profile) => profile.document?.metadata?.name ?? profile.id;

/** The printer identifier the stored profile corrects. */
const printerOf = (profile) => profile.document?.printer?.identifier ?? "—";

/** The target the profile narrows to, or All jobs when it states none (§6.3, §8). */
function targetOf(profile) {
  const target = profile.document?.target;
  if (!target || typeof target !== "object") {
    return "All jobs";
  }
  const parts = [];
  if (target.stock_id) {
    parts.push(`stock ${target.stock_id}`);
  }
  if (target.page_format) {
    parts.push(`page ${target.page_format}`);
  }
  if (target.media_type) {
    parts.push(target.media_type);
  }
  return parts.length > 0 ? parts.join(", ") : "All jobs";
}

/** The offset correction stored in millimeters, or a dash when none is stated. */
function offsetOf(profile) {
  const offset = profile.document?.transform?.offset;
  if (
    !offset ||
    typeof offset !== "object" ||
    (typeof offset.x !== "number" && typeof offset.y !== "number")
  ) {
    return "—";
  }
  return `x ${offset.x ?? 0} mm, y ${offset.y ?? 0} mm`;
}

/** The scale factor stored, uniform or separate, or a dash when none is stated. */
function scaleOf(profile) {
  const scale = profile.document?.transform?.scale;
  if (!scale || typeof scale !== "object") {
    return "—";
  }
  if (typeof scale.uniform === "number") {
    return `uniform ${scale.uniform}`;
  }
  if (typeof scale.x === "number" || typeof scale.y === "number") {
    return `x ${scale.x ?? 1}, y ${scale.y ?? 1}`;
  }
  return "—";
}

/** The rotation angle and optional origin stored, or a dash when none is stated. */
function rotationOf(profile) {
  const rotation = profile.document?.transform?.rotation;
  if (!rotation || typeof rotation !== "object") {
    return "—";
  }
  const parts = [];
  if (typeof rotation.angle === "number") {
    parts.push(`${rotation.angle}°`);
  }
  const origin = rotation.origin;
  if (
    origin &&
    typeof origin === "object" &&
    (typeof origin.x === "number" || typeof origin.y === "number")
  ) {
    parts.push(`origin (${origin.x ?? 0}, ${origin.y ?? 0}) mm`);
  }
  return parts.length > 0 ? parts.join(", ") : "—";
}

/** The scope CalibrationSpec §6.5 states, defaulting to page when omitted. */
const scopeOf = (profile) => profile.document?.scope ?? "page";

/** Enabled defaults to true in CalibrationSpec §5/§6. */
const enabledOf = (profile) => (profile.document?.enabled !== false ? "Yes" : "No");

/** The update time, falling back to creation time, or a dash. */
const updatedOf = (profile) => profile.updated_at ?? profile.created_at ?? "—";

/** The printer id the Printer schema and CalibrationSpec share (API §8.9). */
const idOf = (printer) => printer?.identifier ?? printer?.id;

/** The stock name for the choice, falling back to its id. */
const stockNameOf = (stock) => stock.document?.metadata?.name ?? stock.id;

onMounted(load);
</script>

<style scoped>
.calibrations__controls {
  display: flex;
  gap: 1rem;
  align-items: flex-end;
  margin: 1.5rem 0 1rem;
}

.calibrations__controls label {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.calibrations__problem {
  border-left: 3px solid #a33;
  padding-left: 0.75rem;
}

.calibrations__done {
  border-left: 3px solid #2f7a3f;
  padding-left: 0.75rem;
}

.calibrations__confirm {
  flex-basis: 100%;
  color: #7a2f2f;
}

.calibrations__table {
  border-collapse: collapse;
  margin-bottom: 1rem;
}

.calibrations__table th,
.calibrations__table td {
  text-align: left;
  padding: 0.35rem 1rem 0.35rem 0;
  border-bottom: 1px solid #d8d8d3;
  vertical-align: top;
}

.calibrations__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  align-items: center;
}

.calibrations__pager {
  display: flex;
  gap: 1rem;
  align-items: center;
  margin-bottom: 1rem;
}

.calibrations__start {
  margin-top: 2rem;
  padding-top: 1rem;
  border-top: 1px solid #c9c9c4;
}

.calibrations__panel {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin-top: 2rem;
  padding-top: 1rem;
  border-top: 1px solid #c9c9c4;
}

.calibrations__panel h2 {
  flex-basis: 100%;
  margin: 0;
  font-size: 1.1rem;
}

.calibrations__step {
  flex-basis: 100%;
  margin: 0;
  font-weight: 600;
}

.calibrations__hint {
  flex-basis: 100%;
  margin: 0;
  color: #5b5b54;
}

.calibrations__note {
  flex-basis: 100%;
  margin: 0;
  color: #a33;
}

.calibrations__field {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.calibrations__check {
  flex-direction: row;
  align-items: center;
  gap: 0.4rem;
}

.calibrations__buttons {
  flex-basis: 100%;
  display: flex;
  gap: 0.75rem;
  align-items: center;
}

.calibrations__preview {
  flex-basis: 100%;
  margin: 0;
  padding: 0.75rem;
  background: #f6f6f3;
  border: 1px solid #d8d8d3;
  overflow-x: auto;
  font-size: 0.8rem;
}

.calibrations__warnings {
  flex-basis: 100%;
  border-left: 3px solid #b57b1a;
  padding-left: 0.75rem;
}

.calibrations__warnings p,
.calibrations__warnings ul {
  margin: 0.25rem 0;
}
</style>
