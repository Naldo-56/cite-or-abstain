// The format of data/results.json, written by tools/publish.

export const SYSTEMS = ["model-alone", "basic-rag", "cite-or-abstain"] as const;
export type System = (typeof SYSTEMS)[number];

export const VERDICTS = ["correct", "partial", "wrong", "abstained", "error"] as const;
export type Verdict = (typeof VERDICTS)[number];

export type Expected = "answer" | "abstain" | "correct";
export type Support = "supports" | "partial" | "no";
export type Counts = Record<Verdict, number>;

export type SystemScores = {
  answerable: Counts;
  decline: Counts;
  correct_assumption: Counts;
  all: Counts;
  sheet_found: { count: number; of: number } | null;
  quotes: { found: number; of: number; supports: number; partial: number; no: number } | null;
  median_seconds: number;
};

export type Statement = {
  text: string;
  quote: string | null;
  found: boolean | null;
  support: Support | null;
  support_note: string | null;
  passage: number | null;
};

export type Rejected = {
  text: string;
  quote: string | null;
  quote_status: string;
  missing_figures: string[];
  passage: number | null;
};

export type Passage = {
  sheet: string;
  path: string[];
  conditions: string[];
  notice: string | null;
  text: string;
  quoted: [number, number][];
};

export type Answer = {
  verdict: Verdict;
  note: string | null;
  reason: string | null;
  statements: Statement[];
  rejected: Rejected[];
  passages: Passage[];
  closest: string[];
};

export type Question = {
  id: string;
  type: string;
  expected: Expected;
  question: string;
  facts: string[];
  depends_on_case: boolean;
  official: { sheet: string; conditions: string[]; quote: string }[];
  answers: Record<System, Answer>;
};

export type Sheet = { title: string; url: string; updated: string | null };

export type Results = {
  format_version: 1;
  review: { folder: string; kind: "sample" | "human" };
  source: {
    credit: string;
    licence: string;
    download_url: string;
    file_name: string;
    snapshot_date: string;
    sha256: string;
  };
  model: { name: string; version: string };
  embedding: { name: string; revision: string };
  settings: { threshold: number; limit: number; candidates: number };
  runs: Record<System, { folder: string; date: string; commit: string | { hash: string } }>;
  totals: {
    questions: number;
    answerable: number;
    decline: number;
    correct_assumption: number;
  };
  scores: Record<System, SystemScores>;
  sheets: Record<string, Sheet>;
  questions: Question[];
};

/** data/changes.json, optional: sheets that differ from the ones the test used. */
export type Changes = { checked_at: string; changed: string[]; missing: string[] };
