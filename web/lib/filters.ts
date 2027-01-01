import { SYSTEMS, VERDICTS, type Question, type Verdict } from "./types.ts";

export type Filter = "all" | "differ" | Verdict;
export const FILTERS: Filter[] = ["all", "differ", ...VERDICTS];

export function filterQuestions(questions: Question[], filter: Filter): Question[] {
  if (filter === "all") return questions;
  if (filter === "differ") {
    return questions.filter((q) => new Set(SYSTEMS.map((s) => q.answers[s].verdict)).size > 1);
  }
  return questions.filter((q) => q.answers["cite-or-abstain"].verdict === filter);
}

/** The question named by the address, as in #T01. */
export function fromHash(hash: string, questions: Question[]): Question | undefined {
  return questions.find((q) => `#${q.id}` === hash);
}
