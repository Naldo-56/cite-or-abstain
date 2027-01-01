import type { Metadata } from "next";
import type { Lang } from "./format.ts";
import { TEXTS } from "./i18n.ts";

// Drawn in the address, so that the browser asks for no icon file.
const icon =
  "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Crect width='16' height='16' rx='3' fill='%230b5c8c'/%3E%3Cpath d='M4 5h8M4 8h8M4 11h5' stroke='white' stroke-width='1.5'/%3E%3C/svg%3E";

export function metadata(lang: Lang): Metadata {
  const t = TEXTS[lang];
  return {
    title: `${t.site} : ${t.title}`,
    description: t.description,
    icons: { icon },
  };
}
