// Builds the three sites from the made-up data, then serves them until stopped.
import { execFileSync } from "node:child_process";
import { cpSync, mkdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { extname, join, normalize, resolve } from "node:path";
import type { Results } from "../../lib/types.ts";
import { SITES } from "./sites.ts";

const work = resolve(".e2e");
const fixtures = resolve("tests/fixtures");
rmSync(work, { recursive: true, force: true });
mkdirSync(work);

const human = JSON.parse(readFileSync(join(fixtures, "results.json"), "utf8")) as Results;
human.review.kind = "human";
for (const question of human.questions) {
  question.answers["cite-or-abstain"].verdict =
    question.expected === "abstain" ? "abstained" : "correct";
}
writeFileSync(join(work, "human.json"), JSON.stringify(human));

const data = {
  root: [join(fixtures, "results.json"), join(fixtures, "changes.json")],
  sub: [join(fixtures, "results.json"), join(work, "no-changes.json")],
  human: [join(work, "human.json"), join(work, "no-changes.json")],
};

const types: Record<string, string> = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript",
  ".css": "text/css",
  ".txt": "text/plain; charset=utf-8",
};

for (const name of ["root", "sub", "human"] as const) {
  const { base } = SITES[name];
  const [results, changes] = data[name];
  execFileSync("npm", ["run", "build"], {
    stdio: "inherit",
    env: {
      ...process.env,
      PAGES_BASE_PATH: base,
      RESULTS_FILE: results,
      CHANGES_FILE: changes,
      NEXT_TELEMETRY_DISABLED: "1",
    },
  });
  cpSync("out", join(work, name), { recursive: true });
}

for (const name of ["root", "sub", "human"] as const) {
  const { port, base } = SITES[name];
  const directory = join(work, name);
  createServer((request, response) => {
    const path = normalize(new URL(request.url ?? "/", "http://localhost").pathname);
    let file = path.startsWith(`${base}/`) ? join(directory, path.slice(base.length)) : "";
    if (file && statSync(file, { throwIfNoEntry: false })?.isDirectory()) {
      file = join(file, "index.html");
    }
    const found = file !== "" && statSync(file, { throwIfNoEntry: false })?.isFile();
    if (!found) file = join(directory, "404.html");
    response.writeHead(found ? 200 : 404, {
      "content-type": types[extname(file)] ?? "application/octet-stream",
    });
    response.end(readFileSync(file));
  }).listen(port, "127.0.0.1");
}
