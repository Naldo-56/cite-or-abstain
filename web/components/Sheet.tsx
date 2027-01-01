import { date, type Lang } from "../lib/format.ts";
import { TEXTS } from "../lib/i18n.ts";
import { officialUrl } from "../lib/links.ts";
import type { Results } from "../lib/types.ts";

/** A sheet by its id: title, link to the official site, date. */
export function SheetLink({
  id,
  sheets,
  lang,
}: {
  id: string;
  sheets: Results["sheets"];
  lang: Lang;
}) {
  const t = TEXTS[lang].explore;
  const sheet = sheets[id];
  const url = officialUrl(sheet?.url);
  const name = (
    <>
      {t.sheet} {id}
      {sheet && (
        <>
          {lang === "fr" ? "\u00a0: " : ": "}
          <span lang="fr">{sheet.title}</span>
        </>
      )}
    </>
  );
  return (
    <>
      {url ? <a href={url}>{name}</a> : name}
      {sheet?.updated && <span className="muted"> ({t.updated(date(sheet.updated, lang))})</span>}
    </>
  );
}
