<template>
  <section class="stocks">
    <h1>Stocks</h1>
    <p>
      The label stocks the server stores, one page at a time, as the StockSpec
      documents API §8.4 serves. Each row states the label the stock cuts, the grid
      it repeats and the margins the grid starts from, in millimetres.
    </p>

    <div class="stocks__controls">
      <button type="button" :disabled="loading" @click="load()">Refresh</button>
    </div>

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
        <template v-if="pagination.total_items > 0">This page holds no stock.</template>
        <template v-else>No stocks yet. The server stores no StockSpec document.</template>
      </p>
      <template v-else>
        <p>
          {{ total }} {{ total === 1 ? "stock" : "stocks" }}.
        </p>
        <table class="stocks__table">
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">ID</th>
              <th scope="col">Label</th>
              <th scope="col">Grid</th>
              <th scope="col">Margins</th>
              <th scope="col">Editor</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="stock in stocks" :key="stock.id">
              <td>{{ stock.document?.metadata?.name ?? stock.id }}</td>
              <td>{{ stock.id }}</td>
              <td>{{ labelOf(stock) }}</td>
              <td>{{ gridOf(stock) }}</td>
              <td>{{ marginsOf(stock) }}</td>
              <td>
                <RouterLink :to="editorPath(stock)">Open</RouterLink>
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
  </section>
</template>

<script setup>
import { onMounted, ref } from "vue";

import { request } from "../api/client.js";

const stocks = ref([]);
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

/**
 * Keep what one page of the §6.2 envelope says, so the pager and the count on
 * screen describe the answer the server gave rather than the rows in hand.
 */
function apply(answer) {
  stocks.value = answer.data;
  total.value = answer.pagination.total_items;
  pagination.value = answer.pagination;
}

/** Read one page of the stored stocks (API §8.4). */
async function load(page = pagination.value.page) {
  loading.value = true;
  problem.value = null;
  try {
    apply(await request("/stocks", { query: { page } }));
  } catch (error) {
    problem.value = error;
    stocks.value = [];
  } finally {
    loading.value = false;
  }
}

/**
 * The size of one label the stock cuts (StockSpec §5.3), in the millimetres the
 * specification states. A stock that states no size is reported rather than
 * guessed at.
 */
function labelOf(stock) {
  const label = stock.document?.label;
  if (typeof label?.width !== "number" || typeof label?.height !== "number") {
    return "—";
  }
  return `${label.width} × ${label.height} mm`;
}

/** The grid the stock repeats (§5.4), as rows × columns of labels. */
function gridOf(stock) {
  const grid = stock.document?.grid;
  if (typeof grid?.rows !== "number" || typeof grid?.columns !== "number") {
    return "—";
  }
  return `${grid.rows} × ${grid.columns}`;
}

/** The margins the grid starts from (§5.5), in millimetres. */
function marginsOf(stock) {
  const margins = stock.document?.margins;
  if (typeof margins?.left !== "number" || typeof margins?.top !== "number") {
    return "—";
  }
  return `left ${margins.left} mm, top ${margins.top} mm`;
}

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

.stocks__problem {
  border-left: 3px solid #a33;
  padding-left: 0.75rem;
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

.stocks__pager {
  display: flex;
  gap: 1rem;
  align-items: center;
  margin-bottom: 1rem;
}
</style>
