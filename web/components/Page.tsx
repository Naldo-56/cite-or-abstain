import type { Lang } from "../lib/format.ts";
import { TEXTS } from "../lib/i18n.ts";
import { loadChanges, loadResults } from "../lib/data.ts";
import { summary } from "../lib/summary.ts";
import { Comparison } from "./Comparison.tsx";
import { Explorer } from "./Explorer.tsx";
import { Failures } from "./Failures.tsx";
import { Footer } from "./Footer.tsx";
import { HowItWorks } from "./HowItWorks.tsx";
import { LanguageSwitch } from "./LanguageSwitch.tsx";
import { Limits } from "./Limits.tsx";
import { Review } from "./Review.tsx";

export function Page({ lang }: { lang: Lang }) {
  const t = TEXTS[lang];
  const results = loadResults();
  return (
    <>
      <a className="skip" href="#content">
        {t.skip}
      </a>
      <header>
        <span className="site">{t.site}</span>
        <LanguageSwitch lang={lang} />
      </header>
      <main id="content" tabIndex={-1}>
        <h1>{t.title}</h1>
        <p className="lead">{t.lead(results.totals.questions)}</p>
        <p className="notice">{t.notice}</p>
        <Review kind={results.review.kind} lang={lang} />
        <section aria-labelledby="result">
          <h2 id="result">{t.result}</h2>
          <p className="summary">{summary(results.scores, results.totals, lang)}</p>
        </section>
        <Comparison results={results} lang={lang} />
        <Explorer
          questions={results.questions}
          sheets={results.sheets}
          review={results.review.kind}
          changes={loadChanges()}
          lang={lang}
        />
        <Failures results={results} lang={lang} />
        <HowItWorks results={results} lang={lang} />
        <Limits results={results} lang={lang} />
      </main>
      <Footer results={results} lang={lang} />
    </>
  );
}
