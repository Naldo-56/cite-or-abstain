import { date, type Lang } from "../lib/format.ts";
import { TEXTS } from "../lib/i18n.ts";
import type { Results } from "../lib/types.ts";

export function Limits({ results, lang }: { results: Results; lang: Lang }) {
  const t = TEXTS[lang].limits;
  const items = t.items({
    questions: results.totals.questions,
    model: results.model.name,
    date: date(results.source.snapshot_date, lang),
    sample: results.review.kind === "sample",
  });
  return (
    <section aria-labelledby="limits">
      <h2 id="limits">{t.title}</h2>
      <ul>
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </section>
  );
}
