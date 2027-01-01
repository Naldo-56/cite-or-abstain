import type { Question } from "./types.ts";

export type FailureKind = "wrong" | "partial" | "needless_refusal" | "error";

export type Cause =
  | { kind: "reason"; reason: string }
  | { kind: "sheet_missed"; sheets: string[] }
  | { kind: "rejected"; status: string; figures: string[] }
  | { kind: "unsupported"; support: "partial" | "no"; note: string | null };

export type Failure = {
  question: Question;
  kind: FailureKind;
  note: string | null;
  causes: Cause[];
};

export function failureKind(question: Question): FailureKind | null {
  const { verdict } = question.answers["cite-or-abstain"];
  if (verdict === "wrong" || verdict === "partial" || verdict === "error") return verdict;
  if (verdict === "abstained" && question.expected !== "abstain") return "needless_refusal";
  return null;
}

/** What the saved data says that may explain the failure. It is a lead, not a proof. */
export function causes(question: Question): Cause[] {
  const answer = question.answers["cite-or-abstain"];
  const out: Cause[] = [];
  if (answer.reason) out.push({ kind: "reason", reason: answer.reason });
  const official = [...new Set(question.official.map((o) => o.sheet))];
  // With an empty list the search did not run or found nothing: the reason already says it.
  if (official.length > 0 && answer.closest.length > 0) {
    if (!official.some((sheet) => answer.closest.includes(sheet))) {
      out.push({ kind: "sheet_missed", sheets: official });
    }
  }
  for (const r of answer.rejected) {
    out.push({ kind: "rejected", status: r.quote_status, figures: r.missing_figures });
  }
  for (const s of answer.statements) {
    if (s.support === "partial" || s.support === "no") {
      out.push({ kind: "unsupported", support: s.support, note: s.support_note });
    }
  }
  return out;
}

export function failures(questions: Question[]): Failure[] {
  return questions.flatMap((question) => {
    const kind = failureKind(question);
    if (!kind) return [];
    const note = question.answers["cite-or-abstain"].note || null;
    return [{ question, kind, note, causes: causes(question) }];
  });
}
