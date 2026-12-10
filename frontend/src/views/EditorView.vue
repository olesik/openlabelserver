<template>
  <section class="editor">
    <h1>Label editor</h1>
    <p>
      This screen edits a template the server stores. It reads the RenderSpec
      document — its page, its stock, its layers and its objects — and changes the
      properties RenderSpec publishes. Open a stored template, or create a new one
      from the document on screen; the layout stays whatever the document says.
    </p>

    <form class="editor__open" @submit.prevent="openTemplate">
      <label class="editor__field">
        Template ID
        <input
          v-model="templateId"
          name="template_id"
          required
          pattern="[a-zA-Z0-9_-]+"
        />
      </label>
      <button type="submit" :disabled="opening">
        {{ opening ? "Opening…" : "Open" }}
      </button>
    </form>

    <p v-if="problem" class="editor__problem" role="alert">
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
    <p v-if="opening">Reading the template…</p>

    <template v-if="edited">
      <h2>{{ edited.name }}</h2>
      <p class="editor__summary">
        {{ edited.id }} — page {{ edited.page?.width }} × {{ edited.page?.height }} mm.
        <template v-if="edited.stock">
          {{ edited.stock.rows }} rows by {{ edited.stock.columns }} columns of
          {{ edited.stock.width }} × {{ edited.stock.height }} mm labels.
        </template>
        <template v-else> Page-absolute: the objects sit on the page itself. </template>
        {{ groups.length }} {{ groups.length === 1 ? "layer" : "layers" }}.
      </p>

      <div class="editor__body">
        <div class="editor__outline">
          <h3>Layers and objects</h3>
          <ul class="editor__layers">
            <li v-for="group in groups" :key="group.key">
              <p class="editor__layer">
                {{ group.layer.name }}
                <span class="editor__count">
                  {{ group.entries.length }}
                  {{ group.entries.length === 1 ? "object" : "objects" }}
                </span>
              </p>
              <ul class="editor__objects">
                <li
                  v-for="entry in group.entries"
                  :key="entry.path"
                  :style="{ paddingLeft: `${(entry.path.split('.objects').length - 1) * 1}rem` }"
                >
                  <button
                    type="button"
                    class="editor__object"
                    :class="{ 'editor__object--selected': selected?.path === entry.path }"
                    @click="select(entry)"
                  >
                    <strong>{{ entry.object.id }}</strong>
                    <span class="editor__type">{{ entry.object.type }}</span>
                    <span class="editor__value">{{ describe(entry.object) }}</span>
                  </button>
                </li>
              </ul>
            </li>
          </ul>
          <p v-if="groups.length === 0">This document holds no layers.</p>
        </div>

        <div class="editor__panel">
          <h3>Properties</h3>
          <template v-if="selected">
            <p class="editor__subject">
              <strong>{{ selected.object.id }}</strong> ({{ selected.object.type }}) at
              <code>{{ selected.path }}</code>
            </p>
            <p v-if="fields.length === 0">This object type publishes no editable property.</p>
            <form class="editor__properties">
              <label
                v-for="field in fields"
                :key="field.name"
                class="editor__field"
                :for="fieldId(field)"
              >
                <span>
                  {{ field.label }}
                  <template v-if="field.required">(required)</template>
                </span>
                <input
                  v-if="field.kind === 'number'"
                  :id="fieldId(field)"
                  :name="field.name"
                  type="number"
                  step="any"
                  :value="selected.object[field.name] ?? ''"
                  @input="change(field, $event)"
                />
                <input
                  v-else-if="field.kind === 'boolean'"
                  :id="fieldId(field)"
                  :name="field.name"
                  type="checkbox"
                  :checked="selected.object[field.name] === true"
                  @change="change(field, $event)"
                />
                <select
                  v-else-if="field.kind === 'select'"
                  :id="fieldId(field)"
                  :name="field.name"
                  :value="selected.object[field.name] ?? ''"
                  @change="change(field, $event)"
                >
                  <option v-if="!field.required" value="">Default</option>
                  <option v-for="option in field.options" :key="option" :value="option">
                    {{ option }}
                  </option>
                </select>
                <input
                  v-else
                  :id="fieldId(field)"
                  :name="field.name"
                  type="text"
                  :value="selected.object[field.name] ?? ''"
                  @input="change(field, $event)"
                />
              </label>
            </form>
          </template>
          <p v-else>Select an object to change its properties.</p>
        </div>
      </div>

      <div class="editor__actions">
        <button type="button" :disabled="busy" @click="validate">Validate</button>
        <button type="button" :disabled="busy" @click="save">Save</button>
        <span v-if="dirty" class="editor__dirty">Unsaved changes.</span>
      </div>

      <p v-if="requiredNote" class="editor__required" role="status">{{ requiredNote }}</p>
      <p v-if="checked" class="editor__checked" role="status">
        The server accepts this document.
        <template v-if="checked.warnings?.length">
          <span> It reports these warnings:</span>
          <ul>
            <li v-for="entry in checked.warnings" :key="`${entry.field} ${entry.message}`">
              <strong>{{ entry.field }}</strong>: {{ entry.message }}
            </li>
          </ul>
        </template>
      </p>
      <p v-if="saved" class="editor__saved" role="status">
        Saved. The server holds this document with the id {{ saved.id }}{{ saved.updated_at ? `, updated ${saved.updated_at}` : "" }}.
      </p>
      <p v-if="created" class="editor__saved" role="status">
        Created. The server holds a new template with the id {{ created.id }}.
        This screen now edits it.
      </p>

      <form class="editor__create" @submit.prevent="create">
        <h3>New template from this document</h3>
        <p class="editor__create-hint">
          The server stores a copy of this document under the id and name you give,
          through the create operation API §8.3 publishes. The stored template this
          screen opened is left as it is.
        </p>
        <label class="editor__field">
          New template ID
          <input
            v-model="newId"
            name="new_id"
            required
            pattern="[a-zA-Z0-9_-]+"
          />
        </label>
        <label class="editor__field">
          New name
          <input v-model="newName" name="new_name" required />
        </label>
        <button type="submit" :disabled="creating">
          {{ creating ? "Creating…" : "Create" }}
        </button>
      </form>

      <p class="editor__note">
        Save the document, then open the Preview screen with this template id to see
        the page it renders.
      </p>
    </template>
  </section>
</template>

<script setup>
import { computed, ref } from "vue";

import { request } from "../api/client.js";
import { describe, fieldsFor, objectsOf } from "../editor/document.js";

const templateId = ref("");
const edited = ref(null);
const selected = ref(null);
const problem = ref(null);
const opening = ref(false);
const busy = ref(false);
const dirty = ref(false);
const checked = ref(null);
const saved = ref(null);
const requiredNote = ref(null);
const created = ref(null);
const creating = ref(false);
const newId = ref("");
const newName = ref("");

const entries = computed(() => objectsOf(edited.value));

/**
 * The document's layers in drawing order, each with the objects that sit
 * directly in it or in one of its groups.
 */
const groups = computed(() =>
  (edited.value?.layers ?? []).map((layer, index) => {
    const key = layer.id ?? `layers[${index}]`;
    return {
      key,
      layer,
      entries: entries.value.filter((entry) => entry.layerId === key),
    };
  }),
);

const fields = computed(() => (selected.value ? fieldsFor(selected.value.object.type) : []));

function fieldId(field) {
  return `object-${field.name}`;
}

/**
 * Read one stored template and its RenderSpec document (API §8.3).
 */
async function openTemplate() {
  const id = templateId.value.trim();
  if (!id) {
    return;
  }
  opening.value = true;
  problem.value = null;
  checked.value = null;
  saved.value = null;
  created.value = null;
  requiredNote.value = null;
  try {
    const template = await request(`/templates/${encodeURIComponent(id)}`);
    edited.value = template.document;
    templateId.value = template.document.id ?? id;
    selected.value = null;
    dirty.value = false;
    newId.value = "";
    newName.value = `${edited.value.name ?? id} copy`;
  } catch (error) {
    problem.value = error;
    edited.value = null;
  } finally {
    opening.value = false;
  }
}

function select(entry) {
  selected.value = entry;
  requiredNote.value = null;
}

/**
 * Write a property the panel changed, or remove it when the field was cleared,
 * so an optional property stays absent rather than becoming an empty string.
 *
 * The document is no longer the one the server answered about, so every answer
 * on screen is cleared: a stale "accepts this document" or a stale rejection
 * would describe a document that is no longer on screen.
 *
 * A property the schema requires of this type is not deleted when its field is
 * cleared, because RenderSpec would reject the document. The field keeps the
 * stored value and the screen says why, so a change cannot make a document the
 * server must reject.
 */
function change(field, event) {
  problem.value = null;
  checked.value = null;
  saved.value = null;
  created.value = null;
  requiredNote.value = null;
  const object = selected.value.object;
  if (field.kind === "boolean") {
    if (event.target.checked) {
      object[field.name] = true;
    } else {
      delete object[field.name];
    }
    dirty.value = true;
    return;
  }
  const raw = event.target.value;
  if (raw === "") {
    if (field.required) {
      event.target.value = object[field.name] ?? "";
      requiredNote.value = `RenderSpec requires ${field.name} for a ${object.type} object, so the editor keeps its value.`;
      return;
    }
    delete object[field.name];
  } else if (field.kind === "number") {
    object[field.name] = Number(raw);
  } else {
    object[field.name] = raw;
  }
  dirty.value = true;
}

/**
 * Ask the server to validate the document without storing it (API §8.3), so a
 * rejected edit names its fields before Save.
 */
async function validate() {
  busy.value = true;
  problem.value = null;
  checked.value = null;
  saved.value = null;
  created.value = null;
  requiredNote.value = null;
  try {
    checked.value = await request(`/templates/${encodeURIComponent(edited.value.id)}/validate`, {
      method: "POST",
      body: edited.value,
    });
  } catch (error) {
    problem.value = error;
  } finally {
    busy.value = false;
  }
}

/**
 * Replace the stored document with the one on screen (API §8.3). The answer is
 * the template resource the server now holds, so the screen shows what it stored
 * rather than the document it sent.
 */
async function save() {
  busy.value = true;
  problem.value = null;
  checked.value = null;
  saved.value = null;
  created.value = null;
  requiredNote.value = null;
  try {
    const template = await request(`/templates/${encodeURIComponent(edited.value.id)}`, {
      method: "PUT",
      body: edited.value,
    });
    edited.value = template.document ?? template;
    saved.value = template;
    selected.value = null;
    dirty.value = false;
  } catch (error) {
    problem.value = error;
  } finally {
    busy.value = false;
  }
}

/**
 * Store a copy of the document on screen as a new template (API §8.3).
 *
 * The create operation is how a document joins the catalog, and it validates the
 * body before storing it. The copy takes the id and name the form names and drops
 * the metadata timestamps, which describe the template it was copied from rather
 * than the new one. The answer is the stored template, so the screen holds what
 * the server stored and goes on editing it under its new id.
 */
async function create() {
  const id = newId.value.trim();
  if (!id) {
    return;
  }
  creating.value = true;
  problem.value = null;
  checked.value = null;
  saved.value = null;
  created.value = null;
  requiredNote.value = null;
  try {
    const { created_at, updated_at, ...document } = edited.value;
    const template = await request("/templates", {
      method: "POST",
      body: { ...document, id, name: newName.value.trim() || document.name },
    });
    edited.value = template.document ?? template;
    templateId.value = edited.value.id ?? id;
    selected.value = null;
    dirty.value = false;
    created.value = template;
    newId.value = "";
    newName.value = `${edited.value.name ?? id} copy`;
  } catch (error) {
    problem.value = error;
  } finally {
    creating.value = false;
  }
}
</script>

<style scoped>
.editor__open {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin: 1.5rem 0;
}

.editor__field {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  margin-bottom: 0.5rem;
}

.editor__problem {
  border-left: 3px solid #a33;
  padding-left: 0.75rem;
}

.editor__summary {
  color: #45453f;
}

.editor__body {
  display: flex;
  flex-wrap: wrap;
  gap: 2rem;
  align-items: flex-start;
}

.editor__outline {
  flex: 1 1 18rem;
}

.editor__panel {
  flex: 1 1 22rem;
}

.editor__layers,
.editor__objects {
  list-style: none;
  margin: 0;
  padding: 0;
}

.editor__layer {
  margin: 1rem 0 0.35rem;
  font-weight: 600;
}

.editor__count {
  font-weight: 400;
  color: #5b5b54;
}

.editor__object {
  display: flex;
  gap: 0.5rem;
  align-items: baseline;
  width: 100%;
  text-align: left;
  padding: 0.25rem 0.5rem;
  background: none;
  border: 1px solid transparent;
  border-radius: 3px;
  cursor: pointer;
}

.editor__object--selected {
  border-color: currentColor;
}

.editor__type {
  font-size: 0.85em;
  color: #5b5b54;
}

.editor__value {
  font-size: 0.85em;
  color: #5b5b54;
  margin-left: auto;
  text-align: right;
}

.editor__subject {
  margin-top: 0;
}

.editor__properties {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(9rem, 1fr));
  gap: 0.5rem 1rem;
}

.editor__actions {
  display: flex;
  gap: 1rem;
  align-items: center;
  margin: 1.5rem 0 1rem;
}

.editor__dirty {
  color: #8a5a00;
}

.editor__required {
  color: #8a5a00;
}

.editor__checked,
.editor__saved {
  border-left: 3px solid #2f7a3f;
  padding-left: 0.75rem;
}

.editor__note {
  color: #5b5b54;
}

.editor__create {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin: 1.5rem 0;
  padding-top: 1rem;
  border-top: 1px solid #d8d8d3;
}

.editor__create h3 {
  flex-basis: 100%;
  margin: 0;
  font-size: 1rem;
}

.editor__create-hint {
  flex-basis: 100%;
  margin: 0;
  color: #5b5b54;
}
</style>
