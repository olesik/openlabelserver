<template>
  <section class="stocks">
    <h1>Stocks</h1>
    <p>
      The label stocks the server stores, one page at a time, as the StockSpec
      documents API §8.4 serves. Each row states the label the stock cuts, the grid
      it repeats and the margins the grid starts from, in millimetres.
    </p>

    <!-- API §6.1 publishes `filter`, and §8.4 matches it against the stock's
         `metadata.name`, so a name finds a stock wherever the catalog holds it. -->
    <form class="stocks__controls" @submit.prevent="find">
      <label>
        Name
        <input v-model="filter" name="stock_filter" />
      </label>
      <button type="submit" :disabled="loading">Find</button>
      <button type="button" :disabled="loading" @click="load()">Refresh</button>
    </form>

    <p v-if="done" class="stocks__done" role="status">{{ done }}</p>

    <p v-if="problem" class="stocks__problem" role="alert">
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

    <p v-if="loading">Reading stocks…</p>
    <template v-else>
      <p v-if="stocks.length === 0">
        <template v-if="filter.trim()">
          No stock matches the name {{ filter.trim() }}.
        </template>
        <template v-else-if="pagination.total_items > 0">This page holds no stock.</template>
        <template v-else>No stocks yet. The server stores no StockSpec document.</template>
      </p>
      <template v-else>
        <p>
          {{ pagination.total_items }} {{ pagination.total_items === 1 ? "stock" : "stocks" }}.
        </p>
        <table class="stocks__table">
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">ID</th>
              <th scope="col">Label</th>
              <th scope="col">Grid (rows × columns)</th>
              <th scope="col">Margins</th>
              <th scope="col">Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="stock in stocks" :key="stock.id">
              <td>{{ stock.document?.metadata?.name ?? stock.id }}</td>
              <td>{{ stock.id }}</td>
              <td>{{ labelOf(stock) }}</td>
              <td>{{ gridOf(stock) }}</td>
              <td>{{ marginsOf(stock) }}</td>
              <td class="stocks__actions">
                <!-- One task at a time: the question takes the cell's place until the
                     writer confirms the delete or cancels it. -->
                <template v-if="confirming === stock.id">
                  <span class="stocks__confirm" role="status">
                    Delete the stock {{ nameOf(stock) }}? There is no undo.
                  </span>
                  <button
                    type="button"
                    :disabled="deleting === stock.id"
                    @click="deleteStock(stock)"
                  >
                    {{ deleting === stock.id ? "Deleting…" : "Delete it" }}
                  </button>
                  <button
                    type="button"
                    :disabled="deleting === stock.id"
                    @click="confirming = null"
                  >
                    Cancel
                  </button>
                </template>
                <template v-else>
                  <RouterLink :to="editorPath(stock)">Open</RouterLink>
                  <button type="button" @click="edit(stock)">Change</button>
                  <button type="button" @click="startReplace(stock)">Replace</button>
                  <button type="button" @click="askDelete(stock)">Delete</button>
                </template>
              </td>
            </tr>
          </tbody>
        </table>

        <div v-if="pagination.total_pages > 1" class="stocks__pager">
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

    <!-- API §8.4's `StockPatch` updates metadata only, so the change form states the
         name and the description and leaves the geometry the stock already holds. -->
    <form v-if="editing" class="stocks__create stocks__change" @submit.prevent="change">
      <h2>Change the stock {{ editing.id }}</h2>
      <p class="stocks__create-hint">
        A patch changes the metadata only (§5.1), so the page, the label, the grid
        and the margins stay as they are.
      </p>
      <label class="stocks__field">
        Name
        <input v-model="changeValues.name" name="change_name" required />
      </label>
      <label class="stocks__field">
        Description
        <input v-model="changeValues.description" name="change_description" />
      </label>
      <button type="submit" :disabled="changing">
        {{ changing ? "Saving…" : "Save" }}
      </button>
      <button type="button" :disabled="changing" @click="editing = null">Cancel</button>
      <p v-if="changeNote" class="stocks__create-note stocks__change-note" role="alert">
        {{ changeNote }}
      </p>
    </form>

    <!-- API §8.4 stores a StockSpec document with POST, and replaces the whole
         document with PUT under the stock's own id. The form serves both: the store
         form grows the catalog, and a row's Replace action fills it with the stored
         document to send as a replacement. -->
    <form class="stocks__create stocks__document" @submit.prevent="submitStock">
      <h2>{{ replacing ? `Replace the stock ${replacing.id}` : "Store a stock" }}</h2>
      <p class="stocks__create-hint">
        <template v-if="replacing">
          A replacement states the whole StockSpec document (§4) under the stock's
          own id, through PUT /v1/stocks/{{ replacing.id }} (API §8.4). An optional
          field left empty is left out of the document, and the metadata timestamps
          the stored document states stay as they are. The server's reason stays on
          screen when it refuses the document.
        </template>
        <template v-else>
          The form states the sections StockSpec requires (§4) and the optional
          metadata (§5.1) and geometry (§5.2, §5.3, §5.5, §5.7). A field left empty
          is left out of the document. Its id is the stock's own metadata.id, so a
          stock the catalog already holds is refused (§9.3), and the server's reason
          stays on screen.
        </template>
      </p>
      <label v-if="!replacing" class="stocks__field">
        ID
        <input v-model="values.id" name="stock_id" required />
      </label>
      <p v-else class="stocks__field">
        ID
        <strong>{{ replacing.id }}</strong>
      </p>
      <label class="stocks__field">
        Name
        <input v-model="values.name" name="stock_name" required />
      </label>
      <label class="stocks__field">
        Description
        <input v-model="values.description" name="stock_description" />
      </label>
      <label class="stocks__field">
        Manufacturer
        <input v-model="values.manufacturer" name="stock_manufacturer" />
      </label>
      <label class="stocks__field">
        Part number
        <input v-model="values.part_number" name="stock_part_number" />
      </label>
      <label class="stocks__field">
        Tags, separated by commas
        <input v-model="values.tags" name="stock_tags" />
      </label>
      <label
        v-for="field in PAGE_FIELDS"
        :key="`page-${field.name}`"
        class="stocks__field"
      >
        {{ field.label }}
        <input
          v-model="values[`page_${field.name}`]"
          :name="`page_${field.name}`"
          type="number"
          step="any"
        />
      </label>
      <label class="stocks__field">
        Page format
        <select v-model="values.page_format" name="page_format">
          <option value="">Default</option>
          <option v-for="format in STOCK_PAGE_FORMATS" :key="format" :value="format">
            {{ format }}
          </option>
        </select>
      </label>
      <label v-for="field in STOCK_FIELDS" :key="field.name" class="stocks__field">
        {{ field.label }}
        <input
          v-model="values[field.name]"
          :name="`stock_${field.name}`"
          type="number"
          step="any"
        />
      </label>
      <label class="stocks__field">
        Label shape
        <select v-model="values.shape" name="stock_shape">
          <option value="">Default (rectangle)</option>
          <option
            v-for="shapeOption in STOCK_LABEL_SHAPES"
            :key="shapeOption"
            :value="shapeOption"
          >
            {{ shapeOption }}
          </option>
        </select>
      </label>
      <label class="stocks__field">
        Corner radius (mm)
        <input
          v-model="values.corner_radius"
          name="stock_corner_radius"
          type="number"
          step="any"
        />
      </label>
      <label v-for="field in MARGIN_EDGE_FIELDS" :key="field.name" class="stocks__field">
        {{ field.label }}
        <input
          v-model="values[field.name]"
          :name="`stock_${field.name}`"
          type="number"
          step="any"
        />
      </label>
      <label
        v-for="field in PRINTABLE_AREA_FIELDS"
        :key="field.name"
        class="stocks__field"
      >
        {{ field.label }}
        <input
          v-model="values[field.name]"
          :name="`stock_${field.name}`"
          type="number"
          step="any"
        />
      </label>
      <button type="submit" :disabled="creating || replacingBusy">
        <template v-if="replacing">
          {{ replacingBusy ? "Replacing…" : "Replace" }}
        </template>
        <template v-else>{{ creating ? "Storing…" : "Store" }}</template>
      </button>
      <button
        v-if="replacing"
        type="button"
        :disabled="replacingBusy"
        @click="cancelReplace"
      >
        Cancel
      </button>
      <p v-if="formNote" class="stocks__create-note" role="alert">{{ formNote }}</p>
      <p v-if="stored" class="stocks__stored" role="status">{{ stored }}</p>
    </form>
  </section>
</template>

<script setup>
import { onMounted, ref } from "vue";

import { request } from "../api/client.js";
import {
  MARGIN_EDGE_FIELDS,
  PAGE_FIELDS,
  PRINTABLE_AREA_FIELDS,
  STOCK_FIELDS,
  STOCK_LABEL_SHAPES,
  STOCK_PAGE_FORMATS,
  readStock,
  readStockChange,
  readStockReplace,
} from "../editor/document.js";

const stocks = ref([]);
// The §6.2 envelope's own page and totals, so the pager and the count on screen
// describe the answer the server gave rather than the rows in hand.
const pagination = ref({ page: 1, total_items: 0, total_pages: 0 });
const loading = ref(false);
const problem = ref(null);
// The values the document form holds, and what its last attempt said.
const values = ref(emptyStockValues());
const creating = ref(false);
const formNote = ref(null);
const stored = ref(null);
// The stock the document form replaces, when it replaces one, and whether that
// request is on its way.
const replacing = ref(null);
const replacingBusy = ref(false);
// The stock a delete is removing, and the line the last delete or change left.
const deleting = ref(null);
const done = ref(null);
// The stock whose delete waits for the writer to confirm it.
const confirming = ref(null);
// The stock the change form edits, the values it holds, and what its last attempt
// said.
const editing = ref(null);
const changeValues = ref({ name: "", description: "" });
const changing = ref(false);
const changeNote = ref(null);
// The name the writer looks for, sent as the §6.1 `filter` §8.4 matches against the
// stock's `metadata.name`.
const filter = ref("");

/** The values a blank stock document form starts from. */
function emptyStockValues() {
  return {
    id: "",
    name: "",
    description: "",
    manufacturer: "",
    part_number: "",
    tags: "",
    page_width: "",
    page_height: "",
    page_format: "",
    width: "",
    height: "",
    shape: "",
    corner_radius: "",
    rows: "",
    columns: "",
    margin_left: "",
    margin_top: "",
    margin_right: "",
    margin_bottom: "",
    horizontal_pitch: "",
    vertical_pitch: "",
    printable_left: "",
    printable_top: "",
    printable_right: "",
    printable_bottom: "",
  };
}

/** One document value as the text its form field holds. */
function textOf(value) {
  return value === undefined || value === null ? "" : String(value);
}

/** The form values of one stored stock's whole document, for a replacement. */
function formValuesOf(stock) {
  const document = stock.document ?? {};
  const metadata = document.metadata ?? {};
  const page = document.page ?? {};
  const label = document.label ?? {};
  const grid = document.grid ?? {};
  const margins = document.margins ?? {};
  const pitch = document.pitch ?? {};
  const printable = document.printable_area ?? {};
  return {
    id: stock.id,
    name: textOf(metadata.name),
    description: textOf(metadata.description),
    manufacturer: textOf(metadata.manufacturer),
    part_number: textOf(metadata.part_number),
    tags: Array.isArray(metadata.tags) ? metadata.tags.join(", ") : "",
    page_width: textOf(page.width),
    page_height: textOf(page.height),
    page_format: textOf(page.format),
    width: textOf(label.width),
    height: textOf(label.height),
    shape: textOf(label.shape),
    corner_radius: textOf(label.corner_radius),
    rows: textOf(grid.rows),
    columns: textOf(grid.columns),
    margin_left: textOf(margins.left),
    margin_top: textOf(margins.top),
    margin_right: textOf(margins.right),
    margin_bottom: textOf(margins.bottom),
    horizontal_pitch: textOf(pitch.horizontal),
    vertical_pitch: textOf(pitch.vertical),
    printable_left: textOf(printable.left),
    printable_top: textOf(printable.top),
    printable_right: textOf(printable.right),
    printable_bottom: textOf(printable.bottom),
  };
}

/**
 * One page of the stored stocks (API §8.4), of those whose name matches the text on
 * screen when there is one.
 */
function read(page) {
  return request("/stocks", { query: { page, filter: filter.value.trim() || undefined } });
}

/**
 * Read one page and keep it, so the table, the pager and the count are the answer
 * the server gave. The filter travels with every page, so a pager step and a
 * Refresh keep the search the writer asked for.
 *
 * A page that comes back empty while an earlier page holds stocks is a page the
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
    stocks.value = held.data;
    pagination.value = held.pagination;
  } catch (error) {
    problem.value = error;
    stocks.value = [];
  } finally {
    loading.value = false;
  }
}

/**
 * Store the stock the form states (API §8.4), then read the page again so the
 * catalog on screen is the server's rather than an assumption the store worked.
 *
 * A value the schema would reject is refused before anything is sent, and the
 * server's own answer — a `409` for an id the catalog holds, or the §5.3 errors of
 * a rejected document — stays on screen.
 */
async function create() {
  const read = readStock(values.value);
  if (read.note) {
    formNote.value = read.note;
    stored.value = null;
    return;
  }
  creating.value = true;
  formNote.value = null;
  stored.value = null;
  problem.value = null;
  try {
    const stock = await request("/stocks", { method: "POST", body: read.document });
    stored.value = `Stored the stock ${nameOf(stock)} with the id ${stock.id}.`;
    values.value = emptyStockValues();
    await load();
  } catch (error) {
    problem.value = error;
  } finally {
    creating.value = false;
  }
}

/** Store a stock, or replace the one the form was opened for. */
function submitStock() {
  return replacing.value ? replaceStock() : create();
}

/**
 * Fill the document form with the stock a row names, so the writer replaces its
 * whole StockSpec document through `PUT /v1/stocks/{stock_id}` (API §8.4). The
 * delete question and the change form are other tasks, so opening a replacement
 * closes them.
 */
function startReplace(stock) {
  confirming.value = null;
  editing.value = null;
  replacing.value = stock;
  values.value = formValuesOf(stock);
  formNote.value = null;
  stored.value = null;
  problem.value = null;
  done.value = null;
}

/** Close a replacement without sending it and return the form to a new stock. */
function cancelReplace() {
  replacing.value = null;
  values.value = emptyStockValues();
  formNote.value = null;
}

/**
 * Send the whole StockSpec document the form states to `PUT /v1/stocks/{stock_id}`
 * (API §8.4), keeping the stock's id and the metadata timestamps the stored
 * document states, then read the page again because a new name moves the row in a
 * catalog the server sorts by name.
 *
 * The replacement replaces the whole document, so a field the form leaves empty
 * is left out. The server answers the replaced resource, the §5.2 `404` for a
 * stock another writer removed, or the §5.3 errors of a document it rejects; a
 * refusal keeps the server's reason on screen and the form keeps the values still
 * to send.
 */
async function replaceStock() {
  const stock = replacing.value;
  if (!stock) {
    return;
  }
  const read = readStockReplace(values.value, stock);
  if (read.note) {
    formNote.value = read.note;
    return;
  }
  replacingBusy.value = true;
  formNote.value = null;
  problem.value = null;
  stored.value = null;
  done.value = null;
  try {
    const changed = await request(`/stocks/${encodeURIComponent(stock.id)}`, {
      method: "PUT",
      body: read.document,
    });
    done.value = `Replaced the stock ${nameOf(changed)} with the id ${changed.id}.`;
    replacing.value = null;
    values.value = emptyStockValues();
    await load();
  } catch (error) {
    problem.value = error;
  } finally {
    replacingBusy.value = false;
  }
}

/**
 * Read page one of the stocks the name matches. A filter narrows the catalog, so
 * the answer's first page is where its matches start.
 */
function find() {
  load(1);
}

/**
 * Delete the stock a row names (API §8.4), then read the page again so the table is
 * the server's answer rather than an assumption that the delete worked.
 *
 * The operation answers `204`, or the §5.2 `404` for a stock the catalog no longer
 * holds — one another writer removed since this page was read — so a refusal shows
 * the server's own reason instead of a generic failure.
 */
/**
 * Ask before the delete, because the catalog has no undo and one mistyped click must
 * not remove a stock. The row turns the question into its Delete it and Cancel
 * buttons, and only Delete it sends the request.
 */
function askDelete(stock) {
  confirming.value = stock.id;
  editing.value = null;
  if (replacing.value) {
    cancelReplace();
  }
  done.value = null;
  problem.value = null;
}

async function deleteStock(stock) {
  deleting.value = stock.id;
  problem.value = null;
  done.value = null;
  try {
    await request(`/stocks/${encodeURIComponent(stock.id)}`, { method: "DELETE" });
    done.value = `Deleted the stock ${nameOf(stock)} with the id ${stock.id}.`;
    await load();
  } catch (error) {
    problem.value = error;
  } finally {
    deleting.value = null;
    confirming.value = null;
  }
}

/**
 * Fill the change form with the stock a row names, so the writer keeps a value or
 * writes a new one without copying the id the row already states.
 */
function edit(stock) {
  confirming.value = null;
  if (replacing.value) {
    cancelReplace();
  }
  editing.value = stock;
  changeValues.value = {
    name: stock.document?.metadata?.name ?? "",
    description: stock.document?.metadata?.description ?? "",
  };
  changeNote.value = null;
  problem.value = null;
  done.value = null;
}

/**
 * Send the name and description the form states to `PATCH /v1/stocks/{stock_id}`
 * (API §8.4), then read the page again, because a new name moves the row in a
 * catalog the server sorts by name.
 *
 * The server answers the changed resource, the §5.2 `404` for a stock the catalog no
 * longer holds, or the §5.3 errors of a document it rejects, so a refusal keeps its
 * reason on screen and the form keeps the values still to send.
 */
async function change() {
  const stock = editing.value;
  const read = readStockChange(changeValues.value, stock.document?.metadata);
  if (read.note) {
    changeNote.value = read.note;
    return;
  }
  if (Object.keys(read.patch).length === 0) {
    done.value = `The stock ${stock.id} already states these values.`;
    editing.value = null;
    return;
  }
  changing.value = true;
  changeNote.value = null;
  problem.value = null;
  done.value = null;
  try {
    const changed = await request(`/stocks/${encodeURIComponent(stock.id)}`, {
      method: "PATCH",
      body: read.patch,
    });
    done.value = `Changed the stock ${nameOf(changed)} with the id ${changed.id}.`;
    editing.value = null;
    await load();
  } catch (error) {
    problem.value = error;
  } finally {
    changing.value = false;
  }
}

/**
 * Two numbers of a StockSpec section as one cell, or the dash a document that
 * states neither gets: this screen reports what the document holds rather than
 * guessing at what it meant.
 */
function pair(first, second, format) {
  if (typeof first !== "number" || typeof second !== "number") {
    return "—";
  }
  return format(first, second);
}

/** The name the stock states, or its id when it states none. */
const nameOf = (stock) => stock.document?.metadata?.name ?? stock.id;

/** The label the stock cuts (§5.3), in millimetres. */
const labelOf = (stock) =>
  pair(
    stock.document?.label?.width,
    stock.document?.label?.height,
    (width, height) => `${width} × ${height} mm`,
  );

/** The grid the stock repeats (§5.4). */
const gridOf = (stock) =>
  pair(
    stock.document?.grid?.rows,
    stock.document?.grid?.columns,
    (rows, columns) => `${rows} × ${columns}`,
  );

/** The margins the grid starts from (§5.5): its origin, in millimetres. */
const marginsOf = (stock) =>
  pair(
    stock.document?.margins?.left,
    stock.document?.margins?.top,
    (left, top) => `left ${left} mm, top ${top} mm`,
  );

/**
 * The editor, asked for the stock this row holds. The editor reads that query and
 * puts the stock's grid into the document it opens, so this screen adds no
 * interface of its own.
 */
function editorPath(stock) {
  return { path: "/editor", query: { stock: stock.id } };
}

onMounted(load);
</script>

<style scoped>
.stocks__controls {
  display: flex;
  gap: 1rem;
  align-items: flex-end;
  margin: 1.5rem 0 1rem;
}

.stocks__controls label {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.stocks__problem {
  border-left: 3px solid #a33;
  padding-left: 0.75rem;
}

.stocks__done {
  border-left: 3px solid #2f7a3f;
  padding-left: 0.75rem;
}

.stocks__confirm {
  flex-basis: 100%;
  color: #7a2f2f;
}

.stocks__table {
  border-collapse: collapse;
  margin-bottom: 1rem;
}

.stocks__table th,
.stocks__table td {
  text-align: left;
  padding: 0.35rem 1rem 0.35rem 0;
  border-bottom: 1px solid #d8d8d3;
  vertical-align: top;
}

.stocks__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  align-items: center;
}

.stocks__pager {
  display: flex;
  gap: 1rem;
  align-items: center;
  margin-bottom: 1rem;
}

.stocks__create {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin-top: 2rem;
  padding-top: 1rem;
  border-top: 1px solid #c9c9c4;
}

.stocks__create h2 {
  flex-basis: 100%;
  margin: 0;
  font-size: 1.1rem;
}

.stocks__create-hint {
  flex-basis: 100%;
  margin: 0;
  color: #5b5b54;
}

.stocks__create-note {
  flex-basis: 100%;
  margin: 0;
  color: #a33;
}

.stocks__stored {
  flex-basis: 100%;
  margin: 0;
  border-left: 3px solid #2f7a3f;
  padding-left: 0.75rem;
}

.stocks__field {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}
</style>
