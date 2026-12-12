<template>
  <section class="editor">
    <h1>Label editor</h1>
    <p>
      This screen edits a template the server stores. It reads the RenderSpec
      document — its page, its stock, its layers and its objects — and changes the
      properties RenderSpec publishes. Open a stored template, or create a new one
      from the document on screen; the layout stays whatever the document says.
      Preview renders the document on screen as a render job and shows the page
      beside the form, without storing anything.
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
          <form v-if="groups.length" class="editor__add" @submit.prevent="addObject">
            <h3>Add an object</h3>
            <p class="editor__add-hint">
              The object joins the layer you name with the properties RenderSpec
              requires of its type. Its id must be one that layer does not hold. A
              <code>points</code> list is written as <code>x,y</code> pairs
              separated by spaces, such as <code>0,0 10,0 10,5</code>.
            </p>
            <label class="editor__field">
              Layer
              <select v-model="addLayer" name="add_layer">
                <option v-for="group in groups" :key="group.key" :value="group.key">
                  {{ group.layer.name }}
                </option>
              </select>
            </label>
            <label class="editor__field">
              Type
              <select v-model="addType" name="add_type">
                <option v-for="type in addTypes" :key="type" :value="type">
                  {{ type }}
                </option>
              </select>
            </label>
            <label class="editor__field">
              ID
              <input v-model="addId" name="add_object_id" pattern="[a-zA-Z0-9_-]+" />
            </label>
            <label class="editor__field">
              X (mm)
              <input v-model="addX" name="add_x" type="number" step="any" />
            </label>
            <label class="editor__field">
              Y (mm)
              <input v-model="addY" name="add_y" type="number" step="any" />
            </label>
            <label
              v-for="field in addFields"
              :key="field.name"
              class="editor__field"
              :for="`add-${field.name}`"
            >
              <span>{{ field.label }} (required)</span>
              <select
                v-if="field.kind === 'select'"
                :id="`add-${field.name}`"
                :name="`add_${field.name}`"
                v-model="addValues[field.name]"
              >
                <option v-for="option in field.options" :key="option" :value="option">
                  {{ option }}
                </option>
              </select>
              <!-- An asset field names the ids the document's registry holds, so the
                   image Add makes names an asset the document carries (§8.3). -->
              <select
                v-else-if="field.kind === 'asset'"
                :id="`add-${field.name}`"
                :name="`add_${field.name}`"
                v-model="addValues[field.name]"
              >
                <option v-for="id in assetIds" :key="id" :value="id">{{ id }}</option>
              </select>
              <input
                v-else
                :id="`add-${field.name}`"
                :name="`add_${field.name}`"
                :type="field.kind === 'number' ? 'number' : 'text'"
                :step="field.kind === 'number' ? 'any' : undefined"
                :placeholder="field.kind === 'points' ? '0,0 10,0 10,5' : undefined"
                v-model="addValues[field.name]"
              />
            </label>
            <button type="submit">Add</button>
            <p v-if="addNote" class="editor__add-note" role="alert">{{ addNote }}</p>
          </form>
          <p v-if="groups.length === 0">This document holds no layers.</p>
        </div>

        <div class="editor__canvas">
          <h3>Canvas</h3>
          <p class="editor__canvas-hint">
            The shapes the document draws, in drawing order: a later object covers
            an earlier one. Click a shape to select its object, and drag it to move
            it. A selected object with a size draws its box and three handles: the
            square at the corner changes its size, the square set back from that
            corner scales the object, and the round handle just inside the top edge
            turns it.
            The canvas is a guide, with no fonts, no
            barcode bars and no asset pixels; Preview shows the page the renderer
            makes.
          </p>
          <svg
            class="editor__page"
            :viewBox="`0 0 ${canvasPage.width} ${canvasPage.height}`"
            role="img"
            :aria-label="`The objects of ${edited.name} on its ${canvasPage.stock ? 'label' : 'page'}`"
          >
            <rect
              class="editor__sheet"
              x="0"
              y="0"
              :width="canvasPage.width"
              :height="canvasPage.height"
            />
            <g
              v-for="shape in canvasShapes"
              :key="shape.path"
              class="editor__figure"
              :class="{
                'editor__figure--selected': shape.path === selected?.path,
                'editor__figure--empty': shape.empty,
                'editor__figure--dragging': shape.path === drag?.path,
              }"
              :data-path="shape.path"
              :transform="shape.transform || undefined"
              :opacity="shape.opacity === 1 ? undefined : shape.opacity"
              @pointerdown="startDrag(shape, $event)"
              @pointermove="onDrag"
              @pointerup="endDrag"
              @pointercancel="endDrag"
              @click="onFigureClick(shape)"
            >
              <title>{{ shape.title }}</title>
              <text v-if="shape.element === 'text'" v-bind="shape.attrs">
                {{ shape.text }}
              </text>
              <circle v-else-if="shape.element === 'circle'" v-bind="shape.attrs" />
              <ellipse v-else-if="shape.element === 'ellipse'" v-bind="shape.attrs" />
              <line v-else-if="shape.element === 'line'" v-bind="shape.attrs" />
              <polyline v-else-if="shape.element === 'polyline'" v-bind="shape.attrs" />
              <polygon v-else-if="shape.element === 'polygon'" v-bind="shape.attrs" />
              <path v-else-if="shape.element === 'path'" v-bind="shape.attrs" />
              <rect v-else v-bind="shape.attrs" />
              <!-- The handles sit on the object's own box, so they are drawn only
                   for an object whose document states a size. -->
              <template v-if="shape.path === selected?.path && shape.box">
                <rect
                  class="editor__selection"
                  :x="shape.box.x"
                  :y="shape.box.y"
                  :width="shape.box.width"
                  :height="shape.box.height"
                  vector-effect="non-scaling-stroke"
                />
                <rect
                  v-if="resizeFieldsOf(shape.type)"
                  class="editor__resize"
                  v-bind="handleOf(shape)"
                  vector-effect="non-scaling-stroke"
                  @pointerdown="startResize(shape, $event)"
                  @pointermove="onResize"
                  @pointerup="endResize"
                  @pointercancel="endResize"
                />
                <rect
                  class="editor__scale"
                  v-bind="scaleHandleOf(shape)"
                  vector-effect="non-scaling-stroke"
                  @pointerdown="startScale(shape, $event)"
                  @pointermove="onScale"
                  @pointerup="endScale"
                  @pointercancel="endScale"
                />
                <circle
                  class="editor__turn"
                  v-bind="turnHandleOf(shape)"
                  vector-effect="non-scaling-stroke"
                  @pointerdown="startTurn(shape, $event)"
                  @pointermove="onTurn"
                  @pointerup="endTurn"
                  @pointercancel="endTurn"
                />
              </template>
            </g>
          </svg>
          <p v-if="canvasPage.stock" class="editor__canvas-note">
            The canvas shows one label of the stock. The renderer repeats it across
            the sheet.
          </p>
          <p v-else-if="canvasShapes.length === 0" class="editor__canvas-note">
            This document holds no visible object.
          </p>
        </div>

        <div class="editor__panel">
          <h3>Properties</h3>
          <template v-if="selected">
            <p class="editor__subject">
              <strong>{{ selected.object.id }}</strong> ({{ selected.object.type }}) at
              <code>{{ selected.path }}</code>
            </p>
            <div class="editor__order">
              <button
                type="button"
                class="editor__delete"
                :disabled="busy"
                @click="deleteObject"
              >
                Delete this object
              </button>
              <button type="button" :disabled="busy || !canMoveBack" @click="move(-1)">
                Send back one place
              </button>
              <button type="button" :disabled="busy || !canMoveForward" @click="move(1)">
                Bring forward one place
              </button>
            </div>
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
          <p v-if="editNote" class="editor__edit-note" role="status">
            {{ editNote }}
          </p>
        </div>

        <div class="editor__preview">
          <h3>Preview</h3>
          <p v-if="previewing" class="editor__preview-status">
            <template v-if="previewJob">
              Job {{ previewJob.id }} is {{ previewJob.status }}.
            </template>
            <template v-else>Submitting the document on screen…</template>
          </p>
          <p v-if="previewProblem" class="editor__problem" role="alert">
            {{ previewProblem.message }}
            <template v-if="previewProblem.errors?.length">
              <span> The server named these fields:</span>
              <ul>
                <li
                  v-for="entry in previewProblem.errors"
                  :key="`${entry.field} ${entry.message}`"
                >
                  <strong>{{ entry.field }}</strong>: {{ entry.message }}
                </li>
              </ul>
            </template>
          </p>
          <template v-if="previewUrl">
            <iframe
              class="editor__frame"
              :src="previewUrl"
              :title="`Rendered ${previewName}`"
            ></iframe>
            <p><a :href="previewUrl" :download="previewName">{{ previewName }}</a></p>
          </template>
          <p v-else-if="!previewing && !previewProblem" class="editor__preview-hint">
            Press Preview to render the document on screen. Nothing is stored.
          </p>
        </div>
      </div>

      <div class="editor__actions">
        <button type="button" :disabled="busy" @click="preview">Preview</button>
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
        Preview renders the document as it stands and stores nothing, so an edit that
        is not saved is still the page beside the form. Save keeps the document the
        server holds, and Create stores it as a new template.
      </p>
    </template>
  </section>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useRoute } from "vue-router";

import { request, requestFile } from "../api/client.js";
import { canvasPageOf, canvasShapesOf, resizeFieldsOf } from "../editor/canvas.js";
import {
  ADD_TYPES,
  addTypesFor,
  describe,
  fieldsFor,
  moveObject,
  objectsOf,
  ownerOf,
  pointsOf,
  removeObject,
  requiredFieldsFor,
} from "../editor/document.js";

// A job the server runs finishes long before this; the screen stops following it
// so a job it cannot observe leaves a reason on screen instead of spinning.
const POLL_MS = 500;
const POLL_LIMIT = 120;

// The smallest size a resize leaves on an object, in millimetres. RenderSpec
// requires a positive `width`, `height`, `r`, `rx`, `ry` and `size` for the types
// the canvas resizes, so a resize stops here rather than at zero.
const MIN_SIZE = 0.1;

// RenderSpec publishes no bound on `scale_x` and `scale_y`, but a scale of zero
// collapses an object to nothing, so a scale on the canvas stops here.
const MIN_SCALE = 0.01;

const route = useRoute();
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
const previewing = ref(false);
const previewProblem = ref(null);
const previewJob = ref(null);
const previewUrl = ref(null);
const previewName = ref(null);
const addLayer = ref("");
const addType = ref(ADD_TYPES[0]);
const addId = ref("");
const addX = ref("0");
const addY = ref("0");
const addValues = ref({});
const addNote = ref(null);
const editNote = ref(null);
// The drag in progress: the object it moves, where the pointer started, the x and
// y it started from and the matrix of the layer or group that holds the object.
const drag = ref(null);
const resize = ref(null);
// The turn and the scale in progress: the object they change, the pointer that
// started it and the angle or scales it started from.
const turn = ref(null);
const scaling = ref(null);
// A browser sends a click after a drag ends. That click selects the object again
// and would wipe the note that says where the drag put it, so it is swallowed.
let swallowClick = false;
let timer = null;
let wake = null;
let run = 0;

const entries = computed(() => objectsOf(edited.value));

/** The plane the canvas draws, and each object's shape on it, in drawing order. */
const canvasPage = computed(() => canvasPageOf(edited.value));
const canvasShapes = computed(() => canvasShapesOf(edited.value));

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

/**
 * The array that holds the selected object, and the place it holds it in, so the
 * screen knows whether a step would leave the layer or the group.
 */
const slot = computed(() =>
  selected.value ? ownerOf(edited.value, selected.value.path) : null,
);

const canMoveBack = computed(() => (slot.value ? slot.value.index > 0 : false));

const canMoveForward = computed(() =>
  slot.value ? slot.value.index < slot.value.objects.length - 1 : false,
);

/** The properties the Add form asks for: the ones the chosen type requires. */
const addFields = computed(() => requiredFieldsFor(addType.value));

/** The ids of the assets the open document registers (§8.3). */
const assetIds = computed(() => {
  const assets = Array.isArray(edited.value?.assets) ? edited.value.assets : [];
  return assets.map((asset) => asset.id).filter((id) => typeof id === "string");
});

/** The types the open document lets Add make: an `image` needs a registered asset. */
const addTypes = computed(() => addTypesFor(edited.value));

function fieldId(field) {
  return `object-${field.name}`;
}

/**
 * Start the Add form's values again, one per property the chosen type requires.
 *
 * A required choice starts at its first option, because a required property
 * offers no empty value; the other fields start empty and must be filled.
 */
function resetAddFields() {
  const values = {};
  for (const field of requiredFieldsFor(addType.value)) {
    if (field.kind === "select") {
      values[field.name] = field.options[0];
      continue;
    }
    // A required asset starts at the first asset the document registers, because
    // the form offers the registered ids as choices and no empty one.
    values[field.name] = field.kind === "asset" ? (assetIds.value[0] ?? "") : "";
  }
  addValues.value = values;
  addNote.value = null;
}

watch(addType, resetAddFields, { immediate: true });

/**
 * Read one stored template and its RenderSpec document (API §8.3).
 *
 * `id` is the template to read: the one the form names, or the one a link from
 * another screen named in its query.
 */
async function open(id = templateId.value.trim()) {
  if (!id) {
    return;
  }
  templateId.value = id;
  opening.value = true;
  problem.value = null;
  checked.value = null;
  saved.value = null;
  created.value = null;
  requiredNote.value = null;
  editNote.value = null;
  discardPreview();
  try {
    const template = await request(`/templates/${encodeURIComponent(id)}`);
    edited.value = template.document;
    templateId.value = template.document.id ?? id;
    selected.value = null;
    dirty.value = false;
    newId.value = "";
    newName.value = `${edited.value.name ?? id} copy`;
    const layers = edited.value.layers ?? [];
    const last = layers.length - 1;
    addLayer.value = last < 0 ? "" : (layers[last].id ?? `layers[${last}]`);
    addId.value = "";
    // The type on the form may be one this document does not offer: an `image` on a
    // document that registers no asset.
    if (!addTypes.value.includes(addType.value)) {
      addType.value = addTypes.value[0];
    }
    resetAddFields();
  } catch (error) {
    problem.value = error;
    edited.value = null;
  } finally {
    opening.value = false;
  }
}

/** Open the template the form names. */
function openTemplate() {
  return open(templateId.value.trim());
}

/**
 * Open the template a link named, if one did.
 *
 * The Library links `/editor?template=<id>` for each template it lists, so the
 * editor is reached with a template rather than asking the reader to copy an id
 * the other screen already had. No query opens nothing: the form stays empty.
 */
watch(
  () => route.query.template,
  (id) => {
    if (typeof id === "string" && id.trim()) {
      open(id.trim());
    }
  },
  { immediate: true },
);

function select(entry) {
  selected.value = entry;
  requiredNote.value = null;
  editNote.value = null;
}

/**
 * Select the object a shape on the canvas names, through the path the outline
 * gave it, so the two views always name the same object.
 */
function selectPath(path) {
  const entry = entries.value.find((candidate) => candidate.path === path);
  if (entry) {
    select(entry);
  }
}

/**
 * Remove the selected object from the layer that holds it, or from the group
 * that holds it inside that layer.
 *
 * RenderSpec requires an object's id to be unique in its layer (§11 rule 6) and
 * says nothing else about it: an empty layer and an empty group are valid, so the
 * object goes and the layer and its groups stay. Every answer on screen describes
 * the document before the removal, and the page beside the form rendered the
 * object that is gone, so both go; the change joins the unsaved document.
 */
/**
 * Forget every answer on screen and the page beside the form: each describes the
 * document before an edit, and the edit has just changed it.
 */
function forgetAnswers() {
  problem.value = null;
  checked.value = null;
  saved.value = null;
  created.value = null;
  requiredNote.value = null;
  addNote.value = null;
  editNote.value = null;
  discardPreview();
}

function deleteObject() {
  if (!selected.value) {
    return;
  }
  const id = selected.value.object.id;
  if (!removeObject(edited.value, selected.value.path)) {
    return;
  }
  selected.value = null;
  forgetAnswers();
  dirty.value = true;
  editNote.value = `Removed ${id} from the document. Save stores the change.`;
}

/**
 * Move the selected object one place in the array that holds it: earlier in
 * drawing order (under the object before it) or later (over the object after it).
 *
 * RenderSpec draws a layer's objects, and a group's children, in the order the
 * array holds them (§8.1). The object stays in its layer or group, so the move
 * changes drawing order only. Its path changes with its place, so the screen
 * selects it again by identity. Every answer on screen and the preview page
 * describe the document before the move, so both go; the change joins the
 * unsaved document.
 */
function move(step) {
  if (!selected.value) {
    return;
  }
  const object = selected.value.object;
  const depth = selected.value.path.match(/objects\[/g)?.length ?? 1;
  if (!moveObject(edited.value, selected.value.path, step)) {
    return;
  }
  forgetAnswers();
  selected.value = entries.value.find((entry) => entry.object === object) ?? null;
  dirty.value = true;
  const place = depth > 1 ? "its group" : "the layer";
  const way = step < 0 ? "one place back in" : "one place forward in";
  editNote.value = `Moved ${object.id} ${way} ${place}. Save stores the change.`;
}

function toNumber(value) {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

/** Two decimal places: a length in millimetres, an angle or a scale. */
function round2(value) {
  return Math.round(value * 100) / 100;
}

/**
 * The side of a handle, in the object's own millimetres, so a handle stays inside a
 * small object as well as a large one.
 */
function handleSideOf(shape) {
  return Math.max(0.3, Math.min(2, Math.min(shape.box.width, shape.box.height) / 4));
}

/** The resize handle: a square at the bottom-right corner of the box. */
function handleOf(shape) {
  const side = handleSideOf(shape);
  return {
    x: shape.box.x + shape.box.width - side / 2,
    y: shape.box.y + shape.box.height - side / 2,
    width: side,
    height: side,
  };
}

/**
 * The scale handle: a square inside the bottom-right corner, set back along the
 * box's diagonal, so it never covers the resize handle at that corner.
 */
function scaleHandleOf(shape) {
  const side = handleSideOf(shape);
  const set = side * 1.5 + side / 2;
  return {
    x: shape.box.x + shape.box.width - set,
    y: shape.box.y + shape.box.height - set,
    width: side,
    height: side,
  };
}

/**
 * The turn handle: a circle just inside the middle of the box's top edge, so it
 * stays on the page and inside the box it belongs to.
 */
function turnHandleOf(shape) {
  const side = handleSideOf(shape);
  const radius = side / 2;
  return {
    cx: shape.box.x + shape.box.width / 2,
    cy: shape.box.y + radius + side * 0.75,
    r: radius,
  };
}

/** §8.1: the scale an object states, which the document leaves out when it is one. */
function scaleOf(object, name) {
  return typeof object[name] === "number" && Number.isFinite(object[name]) ? object[name] : 1;
}

/** An angle difference folded into (−180, 180], so a turn takes the short way. */
function wrapDegrees(value) {
  let angle = value % 360;
  if (angle > 180) {
    angle -= 360;
  }
  if (angle <= -180) {
    angle += 360;
  }
  return angle;
}

/** The page point a pointer event names, in millimetres. */
function pagePointOf(event, rect) {
  return {
    x: (event.clientX - rect.left) * (canvasPage.value.width / rect.width),
    y: (event.clientY - rect.top) * (canvasPage.value.height / rect.height),
  };
}

/**
 * A pointer event in the millimetres of the object's parent and from its anchor:
 * the space a turn is measured in.
 */
function pointInParent(event, rect, parent, anchor) {
  const point = pagePointOf(event, rect);
  const { a, b, c, d } = parent;
  const det = a * d - b * c;
  if (!det) {
    return null;
  }
  return {
    x: (d * point.x - c * point.y) / det - anchor.x,
    y: (a * point.y - b * point.x) / det - anchor.y,
  };
}

/**
 * A pointer event in the frame the object's own `scale_x` and `scale_y` stretch, and
 * from its anchor: the space a scale is measured in. RenderSpec turns an object about
 * its anchor (§9), so the parent point is turned back through that rotation.
 */
function pointInOwnAxes(event, rect, parent, anchor, rotation) {
  const point = pointInParent(event, rect, parent, anchor);
  if (!point) {
    return null;
  }
  const angle = (toNumber(rotation) * Math.PI) / 180;
  const cos = Math.cos(angle);
  const sin = Math.sin(angle);
  return { x: cos * point.x + sin * point.y, y: cos * point.y - sin * point.x };
}

/**
 * Start dragging the shape the pointer pressed.
 *
 * The screen reads the page's size on screen once, so a later pointer move can
 * turn a distance in pixels into millimetres. The move starts when the pointer
 * has left the spot it pressed, so a click still only selects.
 */
function startDrag(shape, event) {
  if (busy.value || !shape.parent) {
    return;
  }
  swallowClick = false;
  selectPath(shape.path);
  const entry = entries.value.find((candidate) => candidate.path === shape.path);
  const svg = event.currentTarget.closest?.("svg");
  const rect = svg?.getBoundingClientRect?.();
  if (!entry || !rect?.width || !rect?.height) {
    return;
  }
  drag.value = {
    path: shape.path,
    pointer: event.pointerId,
    screenX: event.clientX,
    screenY: event.clientY,
    x: toNumber(entry.object.x),
    y: toNumber(entry.object.y),
    rect,
    parent: shape.parent,
    moved: false,
  };
  try {
    event.currentTarget.setPointerCapture?.(event.pointerId);
  } catch {
    // A pointer the browser does not track leaves the move to the element itself.
  }
  event.preventDefault?.();
}

/**
 * Move the dragged object by the distance the pointer travelled, measured in the
 * millimetres of the layer or group that holds it.
 *
 * RenderSpec maps an object's own millimetres to the page through the transforms of
 * its ancestors (§9), so a drag inside a turned or scaled group divides the
 * distance by that matrix and keeps the object under the pointer. `x` and `y` are
 * the object's own offsets, so this edit changes no other property.
 */
function onDrag(event) {
  const state = drag.value;
  if (!state) {
    return;
  }
  const entry = entries.value.find((candidate) => candidate.path === state.path);
  if (!entry) {
    drag.value = null;
    return;
  }
  const ratioX = canvasPage.value.width / state.rect.width;
  const ratioY = canvasPage.value.height / state.rect.height;
  const dx = (event.clientX - state.screenX) * ratioX;
  const dy = (event.clientY - state.screenY) * ratioY;
  if (!state.moved && Math.abs(dx) < 0.1 && Math.abs(dy) < 0.1) {
    return;
  }
  const { a, b, c, d } = state.parent;
  const det = a * d - b * c;
  if (!det) {
    return;
  }
      entry.object.x = round2(state.x + (d * dx - c * dy) / det);
    entry.object.y = round2(state.y + (a * dy - b * dx) / det);
  if (!state.moved) {
    state.moved = true;
    forgetAnswers();
    dirty.value = true;
  }
}

/** Finish a drag, and say where the object now sits when it moved. */
function endDrag() {
  const state = drag.value;
  drag.value = null;
  if (!state?.moved) {
    return;
  }
  swallowClick = true;
  const entry = entries.value.find((candidate) => candidate.path === state.path);
  if (entry) {
    editNote.value = `Moved ${entry.object.id} to x ${entry.object.x}, y ${entry.object.y} mm. Save stores the change.`;
  }
}

/**
 * Start resizing the selected object from the handle at its bottom-right corner.
 *
 * The handle sits inside the shape's figure, so the press is stopped before the
 * figure's drag reads it: a press on the handle resizes instead of moving. The
 * screen reads the page's size on screen once, as a drag does.
 */
function startResize(shape, event) {
  if (busy.value || !shape.box || !shape.page) {
    return;
  }
  event.stopPropagation?.();
  event.preventDefault?.();
  swallowClick = false;
  selectPath(shape.path);
  const entry = entries.value.find((candidate) => candidate.path === shape.path);
  const fields = resizeFieldsOf(shape.type);
  const svg = event.currentTarget.closest?.("svg");
  const rect = svg?.getBoundingClientRect?.();
  if (!entry || !fields || !rect?.width || !rect?.height) {
    return;
  }
  resize.value = {
    path: shape.path,
    pointer: event.pointerId,
    screenX: event.clientX,
    screenY: event.clientY,
    sizes: fields.map((name) => toNumber(entry.object[name])),
    fields,
    rect,
    page: shape.page,
    moved: false,
  };
  try {
    event.currentTarget.setPointerCapture?.(event.pointerId);
  } catch {
    // A pointer the browser does not track leaves the move to the element itself.
  }
}

/**
 * Change the resized object's size by the distance the pointer travelled, in the
 * object's own millimetres.
 *
 * RenderSpec maps an object's own millimetres to the page through its own rotation
 * and scale and those of its ancestors (§9), so the distance on the page is turned
 * back through that whole matrix: in a turned or scaled group the corner under the
 * handle stays under the pointer. A type whose size is one number — a `circle`'s
 * `r` and a `qrcode`'s `size` — takes the mean of the two distances, so the handle
 * answers the same along either axis. The size never goes below `MIN_SIZE`, so the
 * document keeps a size the schema accepts.
 */
function onResize(event) {
  const state = resize.value;
  if (!state) {
    return;
  }
  const entry = entries.value.find((candidate) => candidate.path === state.path);
  if (!entry) {
    resize.value = null;
    return;
  }
  const ratioX = canvasPage.value.width / state.rect.width;
  const ratioY = canvasPage.value.height / state.rect.height;
  const dx = (event.clientX - state.screenX) * ratioX;
  const dy = (event.clientY - state.screenY) * ratioY;
  if (!state.moved && Math.abs(dx) < 0.1 && Math.abs(dy) < 0.1) {
    return;
  }
  const { a, b, c, d } = state.page;
  const det = a * d - b * c;
  if (!det) {
    return;
  }
  const ownX = (d * dx - c * dy) / det;
  const ownY = (a * dy - b * dx) / det;
  const [first, second] = state.fields;
  if (second) {
    entry.object[first] = round2(Math.max(MIN_SIZE, state.sizes[0] + ownX));
    entry.object[second] = round2(Math.max(MIN_SIZE, state.sizes[1] + ownY));
  } else {
    entry.object[first] = round2(Math.max(MIN_SIZE, state.sizes[0] + (ownX + ownY) / 2));
  }
  if (!state.moved) {
    state.moved = true;
    forgetAnswers();
    dirty.value = true;
  }
}

/** Finish a resize, and say what size the object now has when it changed. */
function endResize() {
  const state = resize.value;
  resize.value = null;
  if (!state?.moved) {
    return;
  }
  // The click a browser sends after the resize would drop the note; it is swallowed.
  swallowClick = true;
  const entry = entries.value.find((candidate) => candidate.path === state.path);
  if (entry) {
    const sizes = state.fields.map((name) => `${name} ${entry.object[name]}`).join(", ");
    editNote.value = `Resized ${entry.object.id} to ${sizes} mm. Save stores the change.`;
  }
}

/**
 * Start turning the selected object from the round handle on its box.
 *
 * RenderSpec turns an object clockwise about its own anchor (§9), so the screen
 * reads the angle the pointer takes about that anchor, in the space of the layer or
 * group that holds the object, and adds the short way round to the rotation the
 * object already has. The press is stopped before the figure's drag reads it.
 */
function startTurn(shape, event) {
  if (busy.value || !shape.box || !shape.parent) {
    return;
  }
  event.stopPropagation?.();
  event.preventDefault?.();
  swallowClick = false;
  selectPath(shape.path);
  const entry = entries.value.find((candidate) => candidate.path === shape.path);
  const svg = event.currentTarget.closest?.("svg");
  const rect = svg?.getBoundingClientRect?.();
  if (!entry || !rect?.width || !rect?.height) {
    return;
  }
  const anchor = { x: toNumber(entry.object.x), y: toNumber(entry.object.y) };
  const point = pointInParent(event, rect, shape.parent, anchor);
  if (!point || (Math.abs(point.x) < 1e-6 && Math.abs(point.y) < 1e-6)) {
    return;
  }
  turn.value = {
    path: shape.path,
    pointer: event.pointerId,
    screenX: event.clientX,
    screenY: event.clientY,
    rect,
    parent: shape.parent,
    anchor,
    rotation: toNumber(entry.object.rotation),
    angle: (Math.atan2(point.y, point.x) * 180) / Math.PI,
    turned: 0,
    moved: false,
  };
  try {
    event.currentTarget.setPointerCapture?.(event.pointerId);
  } catch {
    // A pointer the browser does not track leaves the turn to the element itself.
  }
}

/**
 * Turn the object by the angle the pointer travels about its anchor, in degrees and
 * rounded to two places. A pointer that does not move leaves the rotation as it is.
 */
function onTurn(event) {
  const state = turn.value;
  if (!state) {
    return;
  }
  const entry = entries.value.find((candidate) => candidate.path === state.path);
  if (!entry) {
    turn.value = null;
    return;
  }
  const point = pointInParent(event, state.rect, state.parent, state.anchor);
  if (!point || (Math.abs(point.x) < 1e-6 && Math.abs(point.y) < 1e-6)) {
    return;
  }
  const angle = (Math.atan2(point.y, point.x) * 180) / Math.PI;
  state.turned += wrapDegrees(angle - state.angle);
  state.angle = angle;
  if (!state.moved && Math.abs(state.turned) < 0.05) {
    return;
  }
  entry.object.rotation = round2(state.rotation + state.turned);
  if (!state.moved) {
    state.moved = true;
    forgetAnswers();
    dirty.value = true;
  }
}

/** Finish a turn, and say what angle the object now has when it changed. */
function endTurn() {
  const state = turn.value;
  turn.value = null;
  if (!state?.moved) {
    return;
  }
  // The click a browser sends after the turn would drop the note; it is swallowed.
  swallowClick = true;
  const entry = entries.value.find((candidate) => candidate.path === state.path);
  if (entry) {
    editNote.value = `Turned ${entry.object.id} to ${entry.object.rotation} degrees. Save stores the change.`;
  }
}

/**
 * Start scaling the selected object from the square set back from its corner.
 *
 * The distance from the anchor is read in the frame the object's own rotation
 * leaves, and divided by the distance the press started at: the press changes
 * nothing, and dragging away from the anchor grows the object along each axis. A
 * scale stays at or above `MIN_SCALE`, so an object never collapses to nothing.
 */
function startScale(shape, event) {
  if (busy.value || !shape.box || !shape.parent) {
    return;
  }
  event.stopPropagation?.();
  event.preventDefault?.();
  swallowClick = false;
  selectPath(shape.path);
  const entry = entries.value.find((candidate) => candidate.path === shape.path);
  const svg = event.currentTarget.closest?.("svg");
  const rect = svg?.getBoundingClientRect?.();
  if (!entry || !rect?.width || !rect?.height) {
    return;
  }
  const anchor = { x: toNumber(entry.object.x), y: toNumber(entry.object.y) };
  const start = pointInOwnAxes(event, rect, shape.parent, anchor, entry.object.rotation);
  if (!start || (Math.abs(start.x) < 1e-3 && Math.abs(start.y) < 1e-3)) {
    return;
  }
  scaling.value = {
    path: shape.path,
    pointer: event.pointerId,
    screenX: event.clientX,
    screenY: event.clientY,
    rect,
    parent: shape.parent,
    anchor,
    rotation: toNumber(entry.object.rotation),
    scales: [scaleOf(entry.object, "scale_x"), scaleOf(entry.object, "scale_y")],
    start,
    moved: false,
  };
  try {
    event.currentTarget.setPointerCapture?.(event.pointerId);
  } catch {
    // A pointer the browser does not track leaves the scale to the element itself.
  }
}

/**
 * Scale the object by the ratio the pointer's distance from its anchor changed, on
 * each of its own axes. An axis whose first distance is zero keeps its scale, because
 * no ratio can be read from it, and neither scale goes under `MIN_SCALE`.
 */
function onScale(event) {
  const state = scaling.value;
  if (!state) {
    return;
  }
  const entry = entries.value.find((candidate) => candidate.path === state.path);
  if (!entry) {
    scaling.value = null;
    return;
  }
  const point = pointInOwnAxes(
    event,
    state.rect,
    state.parent,
    state.anchor,
    state.rotation,
  );
  if (!point) {
    return;
  }
  const ratioX = Math.abs(state.start.x) < 1e-3 ? 1 : point.x / state.start.x;
  const ratioY = Math.abs(state.start.y) < 1e-3 ? 1 : point.y / state.start.y;
  if (!state.moved && Math.abs(ratioX - 1) < 0.01 && Math.abs(ratioY - 1) < 0.01) {
    return;
  }
  entry.object.scale_x = round2(Math.max(MIN_SCALE, state.scales[0] * ratioX));
  entry.object.scale_y = round2(Math.max(MIN_SCALE, state.scales[1] * ratioY));
  if (!state.moved) {
    state.moved = true;
    forgetAnswers();
    dirty.value = true;
  }
}

/** Finish a scale, and say what scales the object now has when it changed. */
function endScale() {
  const state = scaling.value;
  scaling.value = null;
  if (!state?.moved) {
    return;
  }
  // The click a browser sends after the scale would drop the note; it is swallowed.
  swallowClick = true;
  const entry = entries.value.find((candidate) => candidate.path === state.path);
  if (entry) {
    const scales = `scale_x ${entry.object.scale_x}, scale_y ${entry.object.scale_y}`;
    editNote.value = `Scaled ${entry.object.id} to ${scales}. Save stores the change.`;
  }
}

/**
 * Select the shape a press names, unless the press was the end of a drag: that
 * click only repeats the selection the drag made and would drop its note.
 */
function onFigureClick(shape) {
  if (swallowClick) {
    swallowClick = false;
    return;
  }
  selectPath(shape.path);
}

/**
 * Add an object of the chosen type to the chosen layer.
 *
 * RenderSpec requires a `type`, an id no other object in that layer holds
 * (§8.1, §11 rule 6), and each property the type publishes as required
 * (§8.2). The form asks for all of them, so the object joins the document only
 * with values the schema accepts for them; a value outside a type's range stays
 * the server's to reject, and Validate names it. The new object is selected, so
 * its properties open beside the outline.
 */
function addObject() {
  const id = addId.value.trim();
  const layers = edited.value?.layers ?? [];
  const index = layers.findIndex(
    (layer, at) => (layer.id ?? `layers[${at}]`) === addLayer.value,
  );
  if (index < 0) {
    return;
  }
  if (!id) {
    addNote.value = "Add needs an id for the object.";
    return;
  }
  if (!/^[a-zA-Z0-9_-]+$/.test(id)) {
    addNote.value = "The id may hold letters, digits, - and _ only.";
    return;
  }
  if (
    objectsOf(edited.value).some(
      (entry) => entry.layerId === addLayer.value && entry.object.id === id,
    )
  ) {
    addNote.value = `This layer already holds an object with the id ${id}.`;
    return;
  }
  const values = {};
  for (const field of addFields.value) {
    const raw = addValues.value[field.name];
    if (raw === "" || raw === undefined || raw === null) {
      addNote.value = `RenderSpec requires ${field.name} for a ${addType.value} object.`;
      return;
    }
    // A list-valued property is read from the `x,y` pairs the form names, and a
    // shape whose schema names a least number of points is refused below it.
    if (field.kind === "points") {
      const points = pointsOf(raw);
      if (!points) {
        addNote.value = `Add needs ${field.name} as x,y pairs separated by spaces, such as 0,0 10,0 10,5.`;
        return;
      }
      if (field.minItems && points.length < field.minItems) {
        addNote.value = `RenderSpec requires ${field.minItems} points for a ${addType.value} object.`;
        return;
      }
      values[field.name] = points;
      continue;
    }
    if (field.kind === "number") {
      const value = Number(raw);
      if (!Number.isFinite(value)) {
        addNote.value = `Add needs ${field.name} as a number.`;
        return;
      }
      if (field.positive && value <= 0) {
        addNote.value = `RenderSpec requires ${field.name} greater than 0 for a ${addType.value} object.`;
        return;
      }
      values[field.name] = value;
    } else {
      values[field.name] = raw;
    }
  }
  const object = { id, type: addType.value };
  for (const axis of ["x", "y"]) {
    const raw = axis === "x" ? addX.value : addY.value;
    if (raw !== "" && Number.isFinite(Number(raw))) {
      object[axis] = Number(raw);
    }
  }
  Object.assign(object, values);
  const layer = layers[index];
  layer.objects = layer.objects ?? [];
  layer.objects.push(object);
  problem.value = null;
  checked.value = null;
  saved.value = null;
  created.value = null;
  requiredNote.value = null;
  editNote.value = null;
  addNote.value = null;
  addId.value = "";
  discardPreview();
  dirty.value = true;
  selected.value = {
    layerId: addLayer.value,
    path: `layers[${index}].objects[${layer.objects.length - 1}]`,
    object,
  };
  resetAddFields();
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
  editNote.value = null;
  const object = selected.value.object;
  if (field.kind === "boolean") {
    if (event.target.checked) {
      object[field.name] = true;
    } else {
      delete object[field.name];
    }
    discardPreview();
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
  discardPreview();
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
  editNote.value = null;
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
  editNote.value = null;
  discardPreview();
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
 * the server stored and goes on editing it under its new id. The page beside the
 * form rendered the document this copy replaces, so it goes with the answer.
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
  editNote.value = null;
  discardPreview();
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

/** Clear the waiting the preview started, and let its loop see the cancellation. */
function stopWaiting() {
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

/** Release the page the screen showed, so the browser can drop the file. */
function releasePreview() {
  if (previewUrl.value) {
    URL.revokeObjectURL(previewUrl.value);
    previewUrl.value = null;
  }
  previewName.value = null;
}

/**
 * Drop the page and any answer still on its way from the server.
 *
 * The page showed the document the submission carried. Once that document is
 * replaced — by an edit, a save or another template — the page describes a
 * document that is no longer on screen, so it goes with the answer.
 */
function discardPreview() {
  run += 1;
  stopWaiting();
  releasePreview();
  previewJob.value = null;
  previewing.value = false;
  previewProblem.value = null;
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

/** The §5.5 error a job that ended carries, in the server's own words. */
function failure(job) {
  const error = job.error;
  if (!error) {
    return `The job ended ${job.status}.`;
  }
  return [`The job ended ${job.status}:`, error.message, error.detail]
    .filter(Boolean)
    .join(" ");
}

/** The address a completed job's file is served from (API Spec §8.7). */
function outputPath(job) {
  return job.output_url ?? `/render-jobs/${job.id}/output`;
}

/** Ask for the file the completed job rendered and show it. */
async function showPage(mine) {
  const { blob, type } = await requestFile(outputPath(previewJob.value));
  if (mine !== run) {
    return;
  }
  if (type !== "application/pdf") {
    previewProblem.value = new Error(
      `The server answered ${type}, which this screen cannot show.`,
    );
    return;
  }
  previewName.value = `${previewJob.value.id}.pdf`;
  previewUrl.value = URL.createObjectURL(blob);
}

/**
 * Follow the job the submission answered until it finishes, one read per poll
 * interval, then show the page it rendered.
 */
async function followPage(mine) {
  for (let attempt = 0; attempt <= POLL_LIMIT; attempt += 1) {
    if (mine !== run) {
      return;
    }
    const status = previewJob.value.status;
    if (status === "completed") {
      await showPage(mine);
      return;
    }
    if (status === "failed" || status === "cancelled") {
      if (mine === run) {
        previewProblem.value = new Error(failure(previewJob.value));
      }
      return;
    }
    if (attempt === POLL_LIMIT) {
      previewProblem.value = new Error(
        `The job is still ${status} after a minute. The Jobs screen shows it.`,
      );
      return;
    }
    await pause();
    if (mine !== run) {
      return;
    }
    previewJob.value = await request(`/render-jobs/${previewJob.value.id}`);
  }
}

/**
 * Submit the document on screen as a render job and show the page beside it.
 *
 * API §8.7 accepts a `document` instead of a `template_id`, so the page is the
 * edit as it stands rather than what the server last stored. Nothing is stored:
 * the job renders it and the file is released when the page is replaced.
 */
async function preview() {
  discardPreview();
  const mine = run;
  previewing.value = true;
  try {
    previewJob.value = await request("/render-jobs", {
      method: "POST",
      body: { document: edited.value, output: { format: "pdf" } },
    });
    await followPage(mine);
  } catch (error) {
    if (mine === run) {
      previewProblem.value = error;
    }
  } finally {
    if (mine === run) {
      previewing.value = false;
    }
  }
}

onBeforeUnmount(discardPreview);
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

.editor__canvas {
  flex: 1 1 26rem;
}

.editor__page {
  display: block;
  width: 100%;
  height: auto;
  border: 1px solid #999;
  background: #f4f4f4;
}

.editor__sheet {
  fill: #ffffff;
  stroke: #bbbbbb;
  stroke-width: 0.2;
}

.editor__figure {
  cursor: grab;
}

.editor__figure--dragging {
  cursor: grabbing;
}

.editor__figure--selected {
  filter: drop-shadow(0 0 1px #b3261e) drop-shadow(0 0 1px #b3261e);
}

.editor__figure--empty {
  stroke: #7a7a7a;
  stroke-width: 0.3;
  stroke-dasharray: 1 1;
}

.editor__selection {
  fill: none;
  stroke: #b3261e;
  stroke-width: 1;
  stroke-dasharray: 2 2;
  pointer-events: none;
}

.editor__resize {
  fill: #b3261e;
  stroke: #ffffff;
  stroke-width: 1;
  stroke-dasharray: none;
  cursor: nwse-resize;
}

.editor__scale {
  fill: #ffffff;
  stroke: #b3261e;
  stroke-width: 1;
  stroke-dasharray: none;
  cursor: nwse-resize;
}

.editor__turn {
  fill: #b3261e;
  stroke: #ffffff;
  stroke-width: 1;
  stroke-dasharray: none;
  cursor: grab;
}

.editor__canvas-note {
  margin: 0.35rem 0 0;
  font-size: 0.9rem;
  color: #555;
}

.editor__preview {
  flex: 1 1 24rem;
}

.editor__preview-status,
.editor__preview-hint {
  color: #5b5b54;
}

.editor__frame {
  width: 100%;
  height: 30rem;
  border: 1px solid #d8d8d3;
  background: #fff;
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

.editor__add {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: flex-end;
  margin: 1.5rem 0 1rem;
  padding-top: 1rem;
  border-top: 1px solid #d8d8d3;
}

.editor__add h3 {
  flex-basis: 100%;
  margin: 0;
  font-size: 1rem;
}

.editor__add-hint {
  flex-basis: 100%;
  margin: 0;
  color: #5b5b54;
}

.editor__add-note {
  flex-basis: 100%;
  margin: 0;
  color: #a33;
}

.editor__order {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-bottom: 0.75rem;
}

.editor__edit-note {
  border-left: 3px solid #8a5a00;
  padding-left: 0.75rem;
}

.editor__create-hint {
  flex-basis: 100%;
  margin: 0;
  color: #5b5b54;
}
</style>
