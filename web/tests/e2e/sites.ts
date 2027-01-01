export const SITES = {
  // At the root, with a changes file.
  root: { port: 4311, base: "" },
  // Under a sub-path, as on GitHub Pages, without one.
  sub: { port: 4312, base: "/cite-or-abstain" },
  // Marks made by a person, and no failure of cite-or-abstain.
  human: { port: 4313, base: "" },
} as const;

export const url = (site: keyof typeof SITES) =>
  `http://127.0.0.1:${SITES[site].port}${SITES[site].base}/`;
