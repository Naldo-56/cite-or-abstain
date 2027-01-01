import type { Lang } from "../lib/format.ts";
import { TEXTS } from "../lib/i18n.ts";
import type { Results } from "../lib/types.ts";

/** Who made the marks. Shown wherever a score or a verdict is. */
export function Review({ kind, lang }: { kind: Results["review"]["kind"]; lang: Lang }) {
  return <p className={`review review-${kind}`}>{TEXTS[lang].review[kind]}</p>;
}
