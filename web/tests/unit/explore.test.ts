import assert from "node:assert/strict";
import { test } from "node:test";
import { causes, failureKind, failures } from "../../lib/causes.ts";
import { filterQuestions, fromHash } from "../../lib/filters.ts";
import { highlight, segments } from "../../lib/highlight.ts";
import { officialUrl } from "../../lib/links.ts";
import { results } from "./fixture.ts";

const { questions } = results;
const question = (id: string) => questions.find((q) => q.id === id)!;
const ids = (list: { id: string }[]) => list.map((q) => q.id);
const marked = (text: string, ranges: [number, number][]) =>
  segments(text, ranges)
    .filter((s) => s.marked)
    .map((s) => s.text);

test("segments keep the whole text and mark the ranges", () => {
  const parts = segments("abcdefgh", [[5, 7], [1, 3], [2, 4]]);
  assert.equal(parts.map((p) => p.text).join(""), "abcdefgh");
  assert.deepEqual(marked("abcdefgh", [[5, 7], [1, 3], [2, 4]]), ["bcd", "fg"]);
  assert.deepEqual(marked("abc", [[-2, 99], [2, 1]]), ["abc"]);
});

test("offsets count UTF-16 units, as the data does", () => {
  const { statements, passages } = question("T01").answers["basic-rag"];
  const passage = passages[0]!;
  assert.ok(passage.text.includes("📌"));
  assert.deepEqual(marked(passage.text, highlight(passage, statements[0]!.quote!).text), [
    statements[0]!.quote,
  ]);
});

test("a quote gets its own range, and all of them when none matches", () => {
  const passage = {
    ...question("T01").answers["basic-rag"].passages[0]!,
    text: "Un premier point. Un second point.",
    quoted: [[0, 17], [18, 34]] as [number, number][],
    notice: "Avis : tout a changé.",
  };
  assert.deepEqual(highlight(passage, "un  second point").text, [[18, 34]]);
  assert.deepEqual(highlight(passage, "autre chose").text, passage.quoted);
  assert.deepEqual(highlight(passage, "second").text, [[18, 34]]); // joined with another one
  assert.deepEqual(highlight(passage, "tout a changé."), {
    text: [],
    notice: [[7, 21]],
    fromNotice: true,
  });
  // Written otherwise in the notice: still said to come from it, with nothing marked.
  assert.deepEqual(highlight(passage, "Tout  a changé"), {
    text: [],
    notice: [],
    fromNotice: true,
  });
});

test("filters", () => {
  assert.equal(filterQuestions(questions, "all").length, 8);
  assert.equal(filterQuestions(questions, "differ").length, 8);
  assert.deepEqual(ids(filterQuestions(questions, "correct")), ["T01", "T07"]);
  assert.deepEqual(ids(filterQuestions(questions, "error")), ["T08"]);
  const same = structuredClone(question("T01"));
  for (const answer of Object.values(same.answers)) answer.verdict = "correct";
  assert.deepEqual(filterQuestions([same], "differ"), []);
});

test("the address names a question", () => {
  assert.equal(fromHash("#T02", questions)?.id, "T02");
  assert.equal(fromHash("#limits", questions), undefined);
  assert.equal(fromHash("", questions), undefined);
});

test("failures are wrong, partial, errors and needless refusals", () => {
  assert.deepEqual(
    failures(questions).map((f) => [f.question.id, f.kind]),
    [
      ["T02", "needless_refusal"],
      ["T03", "wrong"],
      ["T04", "needless_refusal"],
      ["T08", "error"],
    ],
  );
  assert.equal(failureKind(question("T05")), null); // a refusal that was expected
  const partial = structuredClone(question("T01"));
  partial.answers["cite-or-abstain"].verdict = "partial";
  assert.equal(failureKind(partial), "partial");
});

test("causes come from the data", () => {
  assert.deepEqual(causes(question("T02")), [
    { kind: "reason", reason: "checks_failed" },
    { kind: "rejected", status: "ok", figures: ["6 ans"] },
    { kind: "rejected", status: "not_found", figures: [] },
  ]);
  assert.deepEqual(causes(question("T03")), [{ kind: "unsupported", support: "no", note: null }]);
  assert.deepEqual(causes(question("T04")), [
    { kind: "reason", reason: "model_insufficient" },
    { kind: "sheet_missed", sheets: ["F444"] },
  ]);
  assert.deepEqual(failures([question("T01")]), []);
});

test("only official addresses become links", () => {
  const url = "https://entreprendre.service-public.gouv.fr/vosdroits/F1";
  assert.equal(officialUrl(url), url);
  const other = "https://www.service-public.gouv.fr/particuliers/vosdroits/F2034";
  assert.equal(officialUrl(other), other);
  assert.equal(officialUrl("https://www.service-public.gouv.fr.example.org/F1"), null);
  assert.equal(officialUrl("https://example.org/F1"), null);
  assert.equal(officialUrl("javascript:alert(1)"), null);
  assert.equal(officialUrl(undefined), null);
});
