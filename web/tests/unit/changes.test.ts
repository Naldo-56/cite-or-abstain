import assert from "node:assert/strict";
import { test } from "node:test";
import { changedSheets } from "../../lib/changes.ts";
import { results } from "./fixture.ts";

const question = (id: string) => results.questions.find((q) => q.id === id)!;
const changes = { checked_at: "2027-02-01", changed: ["F222", "F999"], missing: ["F333"] };

test("only the sheets behind a question are reported", () => {
  assert.deepEqual(changedSheets(question("T02"), changes), { changed: ["F222"], missing: [] });
  assert.deepEqual(changedSheets(question("T03"), changes), { changed: [], missing: ["F333"] });
  assert.deepEqual(changedSheets(question("T05"), changes), { changed: [], missing: [] });
});

test("no file, nothing to report", () => {
  assert.deepEqual(changedSheets(question("T02"), null), { changed: [], missing: [] });
});
