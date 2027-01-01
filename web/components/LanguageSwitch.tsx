"use client";

import { useEffect, useState } from "react";
import type { Lang } from "../lib/format.ts";
import { TEXTS } from "../lib/i18n.ts";

const base = process.env.BASE_PATH ?? "";

export function LanguageSwitch({ lang }: { lang: Lang }) {
  // Keeps the chosen question, or the section, across languages.
  const [hash, setHash] = useState("");
  useEffect(() => {
    const read = () => setHash(window.location.hash);
    read();
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []);
  const other = lang === "fr" ? "en" : "fr";
  return (
    <a
      className="switch"
      href={`${base}/${other === "en" ? "en/" : ""}${hash}`}
      hrefLang={other}
      lang={other}
    >
      {TEXTS[lang].switchTo}
    </a>
  );
}
