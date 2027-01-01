import { number, type Lang } from "../lib/format.ts";
import { TEXTS } from "../lib/i18n.ts";
import type { Results } from "../lib/types.ts";

export function HowItWorks({ results, lang }: { results: Results; lang: Lang }) {
  const t = TEXTS[lang].how;
  const { limit, threshold } = results.settings;
  return (
    <section aria-labelledby="how">
      <h2 id="how">{t.title}</h2>
      <p>{t.intro}</p>
      <ol className="flow">
        {t.steps(limit, number(threshold, lang, 3)).map((step) => (
          <li key={step.name}>
            <div className="step">
              <strong>{step.name}</strong>
              <span>{step.text}</span>
            </div>
            {step.stop && (
              <p className="stop">
                <span className="label">{t.stopLabel}</span> {step.stop}
              </p>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}
