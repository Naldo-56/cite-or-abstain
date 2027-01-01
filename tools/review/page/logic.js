"use strict";

// What can be tested without a browser: the marks, their validation and the lock of step 1.

const MARKS = {
  answers: ["correct", "partial", "wrong", "abstained"],
  quotes: ["supports", "partial", "no"],
};
const FILE_KEYS = ["format_version", "review_id", "step", "answers", "quotes", "saved_at"];

function knownIds(data) {
  return {
    review: data.review_id,
    answers: data.questions.flatMap((question) => question.answers.map((card) => card.id)),
    quotes: data.questions.flatMap((question) => (question.quotes || []).map((item) => item.id)),
  };
}

function emptyState() {
  return { step: 1, answers: {}, quotes: {} };
}

function isObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function hasKeys(value, names) {
  return isObject(value) && Object.keys(value).length === names.length &&
    names.every((name) => Object.hasOwn(value, name));
}

function countMarked(entries, ids) {
  return ids.filter((id) => Object.hasOwn(entries, id) && entries[id].mark !== null).length;
}

function allMarked(entries, ids) {
  return countMarked(entries, ids) === ids.length;
}

// A marks file or the saved copy, as {state} or {error}. Nothing is repaired.
function readMarks(text, ids) {
  let value;
  try {
    value = JSON.parse(text);
  } catch {
    return { error: "This is not a JSON file." };
  }
  if (!hasKeys(value, FILE_KEYS) || value.format_version !== 1) {
    return { error: "This is not a marks file." };
  }
  if (value.review_id !== ids.review) {
    return { error: "These marks belong to another review." };
  }
  if ((value.step !== 1 && value.step !== 2) || typeof value.saved_at !== "string") {
    return { error: "This is not a marks file." };
  }
  for (const kind of ["answers", "quotes"]) {
    if (!isObject(value[kind])) {
      return { error: "This is not a marks file." };
    }
    const known = new Set(ids[kind]);
    for (const [id, entry] of Object.entries(value[kind])) {
      if (!known.has(id)) {
        return { error: "The file holds an unknown id." };
      }
      if (!hasKeys(entry, ["mark", "note"]) || typeof entry.note !== "string" ||
          (entry.mark !== null && !MARKS[kind].includes(entry.mark))) {
        return { error: "The file holds a value that is not allowed." };
      }
    }
  }
  if (value.step === 1 && Object.keys(value.quotes).length > 0) {
    return { error: "The file marks quotes before the answers are locked." };
  }
  if (value.step === 2 && !allMarked(value.answers, ids.answers)) {
    return { error: "The file is locked but some answers are not marked." };
  }
  return { state: { step: value.step, answers: value.answers, quotes: value.quotes } };
}

function marksFile(state, reviewId, savedAt) {
  return {
    format_version: 1,
    review_id: reviewId,
    step: state.step,
    answers: state.answers,
    quotes: state.quotes,
    saved_at: savedAt,
  };
}

// Change a mark or a note. Answers are open in step 1 only, quotes in step 2 only.
function setEntry(state, ids, kind, id, changes) {
  const open = state.step === (kind === "answers" ? 1 : 2);
  const allowed = changes.mark === undefined || MARKS[kind].includes(changes.mark);
  if (!open || !allowed || !ids[kind].includes(id)) {
    return false;
  }
  const entry = { mark: null, note: "", ...state[kind][id], ...changes };
  if (entry.mark === null && entry.note === "") {
    delete state[kind][id];
  } else {
    state[kind][id] = entry;
  }
  return true;
}

function lock(state, ids) {
  if (state.step !== 1 || !allMarked(state.answers, ids.answers)) {
    return false;
  }
  state.step = 2;
  return true;
}

function hasMarks(state) {
  return state.step === 2 || Object.keys(state.answers).length > 0;
}

// Why a loaded file may not take the place of the current marks, or null.
function replaceError(current, loaded) {
  if (current.step !== 2) {
    return null;
  }
  const ids = Object.keys(current.answers);
  const same = loaded.step === 2 && Object.keys(loaded.answers).length === ids.length &&
    ids.every((id) => Object.hasOwn(loaded.answers, id) &&
      loaded.answers[id].mark === current.answers[id].mark &&
      loaded.answers[id].note === current.answers[id].note);
  return same ? null : "Your answers are locked and this file would change them.";
}

if (typeof module === "object") {
  module.exports = {
    knownIds, emptyState, countMarked, allMarked, readMarks, marksFile, setEntry, lock,
    hasMarks, replaceError,
  };
}
