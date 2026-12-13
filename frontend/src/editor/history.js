import { shallowRef } from "vue";

/**
 * The edits a writer made in the editor, so an undo takes one back and a redo puts
 * it again.
 *
 * The history keeps a copy of the document before each edit. A copy, not the
 * document itself: the edit changes the document the screen holds, and a state
 * kept for an undo must stay the one it was. RenderSpec documents are JSON, so a
 * copy is a JSON round trip.
 */

// How many edits one session keeps. The oldest falls off when the limit is
// reached, so a long session cannot grow without bound.
export const HISTORY_LIMIT = 100;

/** A copy of a document, so a later edit cannot change a state kept for an undo. */
export function copyOf(document) {
  if (document === null || document === undefined) {
    return document;
  }
  return JSON.parse(JSON.stringify(document));
}

/**
 * A history of the document states an editor passed through.
 *
 * `remember()` keeps the state an edit is about to replace, `undo()` and `redo()`
 * take one step back or forward and answer the state to show, and `reset()` forgets
 * every step, as a newly opened document starts with none.
 *
 * The two lists are shallow references: the screen reads their length in a
 * computed, and a kept document is a plain object that Vue has no reason to make
 * reactive. Each step replaces a list as a whole, which is the change Vue tracks.
 */
export function createHistory(limit = HISTORY_LIMIT) {
  const past = shallowRef([]);
  const future = shallowRef([]);
  // The field the last kept state came from, so typing one value is one edit.
  let last = null;

  /**
   * Keep `state`, the document as it stood before an edit.
   *
   * `key` names the field the edit came from. A second change to the same field,
   * with no other step between, joins the state the first one kept, so a value
   * typed letter by letter is one undo rather than one per letter. A `key` that is
   * null is an edit of its own. Answers true when it kept a state.
   */
  function remember(state, key = null) {
    if (key !== null && key === last) {
      return false;
    }
    const kept = [...past.value, copyOf(state)];
    past.value = kept.length > limit ? kept.slice(kept.length - limit) : kept;
    // An edit after an undo replaces the steps a redo would have taken.
    future.value = [];
    last = key;
    return true;
  }

  /** Take one step back and answer the state before the last edit, or null. */
  function undo(state) {
    const kept = past.value;
    if (kept.length === 0) {
      return null;
    }
    const before = kept[kept.length - 1];
    past.value = kept.slice(0, -1);
    future.value = [...future.value, copyOf(state)];
    last = null;
    return before;
  }

  /** Take one step forward and answer the state after the last undo, or null. */
  function redo(state) {
    const kept = future.value;
    if (kept.length === 0) {
      return null;
    }
    const after = kept[kept.length - 1];
    future.value = kept.slice(0, -1);
    past.value = [...past.value, copyOf(state)];
    last = null;
    return after;
  }

  /** Forget every step: a document that just opened has no edit behind it. */
  function reset() {
    past.value = [];
    future.value = [];
    last = null;
  }

  /** Let the next change to a field be an edit of its own again. */
  function forget() {
    last = null;
  }

  return { past, future, remember, undo, redo, reset, forget };
}
