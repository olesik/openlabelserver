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
// The §6.2 envelope's own page and totals, so the pager and the count on screen
// describe the answer the server gave rather than the rows in hand.
const pagination = ref({ page: 1, total_items: 0, total_pages: 0 });
const loading = ref(false);
const problem = ref(null);

/** Read one page of the stored stocks (API §8.4). */
async function load(page = pagination.value.page) {
  loading.value = true;
  problem.value = null;
  try {
    const answer = await request("/stocks", { query: { page } });
    stocks.value = answer.data;
    pagination.value = answer.pagination;
  } catch (error) {
    problem.value = error;
    stocks.value = [];
  } finally {
    loading.value = false;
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
