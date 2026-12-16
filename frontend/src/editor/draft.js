/**
 * The editor's browser-stored draft of one template.
 *
 * The open document lives in the screen and its undo history lives in memory, so
 * a reload, a crash or a closed tab loses unsaved edits. A draft keeps the last
 * unsaved document under the template's id in `localStorage`, so opening the
 * template again can offer the edits back. One entry is kept per template; saving,
 * creating or discarding the edits removes it.
 *
 * Storage is a browser facility, not an interface of the API: every call answers
 * false or null when the browser refuses storage or holds a draft it cannot read,
 * so the editor keeps working without a draft.
 */

// Every draft key starts with this prefix and ends with the template id.
const PREFIX = "openlabelserver.editor.draft.";

/** The storage key one template's draft is kept under. */
export function draftKeyOf(id) {
  return `${PREFIX}${id}`;
}

/** The browser store, or null when no store is available in this environment. */
function store() {
  try {
    return typeof window !== "undefined" && window.localStorage
      ? window.localStorage
      : null;
  } catch {
    return null;
  }
}

/**
 * The draft the browser holds for template `id`: `{ id, saved_at, document }`, or
 * null when there is none, the entry cannot be read, or it names another template.
 */
export function readDraft(id) {
  if (!id) {
    return null;
  }
  const storage = store();
  if (!storage) {
    return null;
  }
  try {
    const raw = storage.getItem(draftKeyOf(id));
    if (!raw) {
      return null;
    }
    const draft = JSON.parse(raw);
    if (!draft || typeof draft !== "object" || !draft.document || typeof draft.document !== "object") {
      return null;
    }
    if (draft.id !== undefined && draft.id !== id) {
      return null;
    }
    return draft;
  } catch {
    return null;
  }
}

/**
 * Store `document` as the draft of template `id`, with the time it was saved.
 * Answers true when the browser stored it, and false when storage is absent, full
 * or refused.
 */
export function writeDraft(id, document) {
  if (!id) {
    return false;
  }
  const storage = store();
  if (!storage) {
    return false;
  }
  try {
    storage.setItem(
      draftKeyOf(id),
      JSON.stringify({ id, saved_at: new Date().toISOString(), document }),
    );
    return true;
  } catch {
    return false;
  }
}

/** Remove the draft of template `id`, when the browser holds one. */
export function removeDraft(id) {
  if (!id) {
    return;
  }
  const storage = store();
  if (!storage) {
    return;
  }
  try {
    storage.removeItem(draftKeyOf(id));
  } catch {
    // The browser refused the store, so there is no draft to remove.
  }
}
