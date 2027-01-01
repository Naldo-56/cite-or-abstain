import { failures, type Cause } from "../lib/causes.ts";
import type { Lang } from "../lib/format.ts";
import { TEXTS } from "../lib/i18n.ts";
import type { Results } from "../lib/types.ts";
import { reasonText, rejectedText } from "./Answer.tsx";
import { Review } from "./Review.tsx";

function causeText(cause: Cause, lang: Lang): React.ReactNode {
  const t = TEXTS[lang].failures;
  switch (cause.kind) {
    case "reason":
      return reasonText(cause.reason, lang);
    case "sheet_missed":
      return t.sheetMissed(cause.sheets.join(", "));
    case "rejected":
      return t.rejected(rejectedText(cause.status, cause.figures, lang));
    case "unsupported":
      return (
        <>
          {t.unsupported[cause.support]}
          {cause.note && <span lang="fr"> {cause.note}</span>}
        </>
      );
  }
}

export function Failures({ results, lang }: { results: Results; lang: Lang }) {
  const t = TEXTS[lang].failures;
  const list = failures(results.questions);
  return (
    <section aria-labelledby="failures">
      <h2 id="failures">{t.title}</h2>
      <Review kind={results.review.kind} lang={lang} />
      {list.length === 0 ? (
        <p>{t.none(results.questions.length)}</p>
      ) : (
        <>
          <p>{t.intro}</p>
          <ul className="failures">
            {list.map(({ question, kind, note, causes }) => (
              <li key={question.id}>
                <h3>
                  <a href={`#${question.id}`}>
                    {question.id} <span lang="fr">{question.question}</span>
                  </a>
                </h3>
                <p className={kind === "partial" ? "tag tag-partial" : "tag tag-wrong"}>
                  {t.kinds[kind]}
                </p>
                {note && (
                  <p>
                    <span className="label">{t.note}</span> <span lang="fr">{note}</span>
                  </p>
                )}
                <h4>{t.cause}</h4>
                {causes.length === 0 ? (
                  <p>{t.noCause}</p>
                ) : (
                  <ul>
                    {causes.map((cause, i) => (
                      <li key={i}>{causeText(cause, lang)}</li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
