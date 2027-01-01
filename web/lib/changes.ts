import { SYSTEMS, type Changes, type Question } from "./types.ts";

/** The sheets behind a question, official or used by an answer, that differ since the test. */
export function changedSheets(
  question: Question,
  changes: Changes | null,
): { changed: string[]; missing: string[] } {
  const behind = new Set([
    ...question.official.map((o) => o.sheet),
    ...SYSTEMS.flatMap((s) => question.answers[s].passages.map((p) => p.sheet)),
  ]);
  const listed = (ids: string[] | undefined) => (ids ?? []).filter((id) => behind.has(id));
  return { changed: listed(changes?.changed), missing: listed(changes?.missing) };
}
