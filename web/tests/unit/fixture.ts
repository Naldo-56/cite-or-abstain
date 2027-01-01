import { readFileSync } from "node:fs";
import type { Results } from "../../lib/types.ts";

export const results = JSON.parse(
  readFileSync(new URL("../fixtures/results.json", import.meta.url), "utf8"),
) as Results;
