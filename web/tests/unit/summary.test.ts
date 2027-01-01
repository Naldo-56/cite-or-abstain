import assert from "node:assert/strict";
import { test } from "node:test";
import { date, percent } from "../../lib/format.ts";
import { summary } from "../../lib/summary.ts";
import type { Results } from "../../lib/types.ts";

const totals = { questions: 40, answerable: 30, decline: 8, correct_assumption: 2 };

function scores(ours: number[], theirs: number[]): Results["scores"] {
  const of = ([correct, wrong, refused]: number[]) => ({
    answerable: { correct, abstained: refused },
    all: { wrong },
  });
  return { "cite-or-abstain": of(ours), "basic-rag": of(theirs) } as unknown as Results["scores"];
}

const cases = [
  { name: "better", ours: [25, 1, 1], theirs: [20, 6, 3], words: ["plus", "moins", "moins"] },
  { name: "equal", ours: [20, 4, 2], theirs: [20, 4, 2], words: ["autant", "autant", "autant"] },
  { name: "worse", ours: [12, 9, 11], theirs: [22, 5, 0], words: ["moins", "plus", "plus"] },
];
const english: Record<string, string> = { plus: "more", moins: "fewer", autant: "as many" };

for (const { name, ours, theirs, words } of cases) {
  test(`the sentence is true when cite-or-abstain is ${name}`, () => {
    const count = (i: number, each: string, against: string) =>
      ours[i] === theirs[i] ? `${ours[i]} ${each}` : `${ours[i]} ${against} ${theirs[i]}`;

    const fr = summary(scores(ours, theirs), totals, "fr");
    assert.ok(fr.includes(`${words[0]} de réponses justes (${count(0, "chacun", "contre")}, sur 30)`), fr);
    assert.ok(fr.includes(`${words[1]} de réponses fausses (${count(1, "chacun", "contre")}, sur 40)`), fr);
    assert.ok(fr.includes(`${words[2]} de refus inutiles (${count(2, "chacun", "contre")}, sur 30)`), fr);

    const en = summary(scores(ours, theirs), totals, "en");
    const nouns = ["correct answers", "wrong answers", "needless refusals"];
    nouns.forEach((noun, i) => {
      assert.ok(en.includes(`${english[words[i]!]} ${noun} (${count(i, "each", "against")},`), en);
    });
  });
}

test("no wrong answer on either side is said plainly", () => {
  const none = scores([18, 0, 6], [24, 0, 1]);
  assert.match(
    summary(none, totals, "fr"),
    /moins de réponses justes \(18 contre 24, sur 30\), aucune réponse fausse, tout comme basic-rag \(sur 40\) et plus de refus inutiles/,
  );
  assert.match(
    summary(none, totals, "en"),
    /fewer correct answers \(18 against 24, out of 30\), no wrong answer, just like basic-rag \(out of 40\) and more needless refusals/,
  );
});

test("percentages are rounded and written as the language does", () => {
  assert.equal(percent(2, 3, "en"), "67%");
  assert.equal(percent(18, 30, "fr"), "60\u00a0%");
  assert.equal(percent(0, 8, "en"), "0%");
  assert.equal(percent(0, 0, "en"), "—");
});

test("dates are written out without moving to another day", () => {
  assert.equal(date("2027-01-01", "fr"), "1er janvier 2027");
  assert.equal(date("2027-01-01T23:59:00+00:00", "en"), "1 January 2027");
  assert.equal(date("2027-01-21", "fr"), "21 janvier 2027");
  assert.equal(date("unknown", "en"), "unknown");
});
