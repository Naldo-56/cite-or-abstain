// Read while the site is built: the exported pages ask for nothing.
import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import type { Changes, Results } from "./types.ts";

function file(variable: string, fallback: string): string {
  return resolve(process.env[variable] || fallback);
}

export function loadResults(): Results {
  const path = file("RESULTS_FILE", "data/results.json");
  const results = JSON.parse(readFileSync(path, "utf8")) as Results;
  if (results.format_version !== 1) {
    throw new Error(`Unknown format_version in ${path}: ${results.format_version}`);
  }
  return results;
}

export function loadChanges(): Changes | null {
  const path = file("CHANGES_FILE", "data/changes.json");
  return existsSync(path) ? (JSON.parse(readFileSync(path, "utf8")) as Changes) : null;
}
