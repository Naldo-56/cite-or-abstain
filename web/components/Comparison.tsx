import { date, number, percent, type Lang } from "../lib/format.ts";
import { TEXTS } from "../lib/i18n.ts";
import { SYSTEMS, VERDICTS, type Results, type SystemScores } from "../lib/types.ts";
import { Review } from "./Review.tsx";

function Count({ count, of, lang }: { count: number; of: number; lang: Lang }) {
  return (
    <>
      {count}
      <span className="percent"> ({percent(count, of, lang)})</span>
    </>
  );
}

export function Comparison({ results, lang }: { results: Results; lang: Lang }) {
  const t = TEXTS[lang];
  const { scores, totals, settings } = results;
  const rows = t.compare.rows;
  const none = (
    <>
      <span aria-hidden="true">—</span>
      <span className="hidden">{t.compare.notApplicable}</span>
    </>
  );
  const count = (value: number, of: number) => <Count count={value} of={of} lang={lang} />;
  const ratio = (value: number, of: number) => (
    <>
      {value}/{of}
      <span className="percent"> ({percent(value, of, lang)})</span>
    </>
  );

  const table: [string, (s: SystemScores) => React.ReactNode][] = [
    [rows.correct(totals.answerable), (s) => count(s.answerable.correct, totals.answerable)],
    [rows.partial(totals.answerable), (s) => count(s.answerable.partial, totals.answerable)],
    [rows.wrong(totals.questions), (s) => count(s.all.wrong, totals.questions)],
    [rows.rightRefusals(totals.decline), (s) => count(s.decline.abstained, totals.decline)],
    [
      rows.needlessRefusals(totals.answerable),
      (s) => count(s.answerable.abstained, totals.answerable),
    ],
    [
      rows.falseAssumption(totals.correct_assumption),
      (s) => count(s.correct_assumption.correct, totals.correct_assumption),
    ],
    [
      rows.sheetFound(settings.limit),
      (s) => (s.sheet_found ? ratio(s.sheet_found.count, s.sheet_found.of) : none),
    ],
    [rows.quotesFound, (s) => (s.quotes ? ratio(s.quotes.found, s.quotes.of) : none)],
    [rows.quotesSupport, (s) => (s.quotes ? ratio(s.quotes.supports, s.quotes.of) : none)],
    [rows.median, (s) => `${number(s.median_seconds, lang)}\u00a0${t.compare.seconds}`],
  ];

  return (
    <section aria-labelledby="compare">
      <h2 id="compare">{t.compare.title}</h2>
      <Review kind={results.review.kind} lang={lang} />
      <h3>{t.compare.chart}</h3>
      <p>{t.compare.intro(totals.answerable)}</p>
      <div className="charts">
        {SYSTEMS.map((system) => (
          <div key={system} className="chart">
            <h4>{system}</h4>
            <p className="muted">{t.systems[system]}</p>
            <div className="bar" aria-hidden="true">
              {VERDICTS.map((verdict) => {
                const value = scores[system].answerable[verdict];
                return value > 0 ? (
                  <span key={verdict} className={`fill-${verdict}`} style={{ flexGrow: value }} />
                ) : null;
              })}
            </div>
            <ul className="legend">
              {VERDICTS.map((verdict) => (
                <li key={verdict}>
                  <span className={`swatch fill-${verdict}`} aria-hidden="true" />
                  {t.bar[verdict]} <strong>{scores[system].answerable[verdict]}</strong>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <table>
        <caption>{t.compare.table}</caption>
        <thead>
          <tr>
            <th scope="col">{t.compare.measure}</th>
            {SYSTEMS.map((system) => (
              <th key={system} scope="col">
                {system}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {table.map(([label, cell]) => (
            <tr key={label}>
              <th scope="row">{label}</th>
              {SYSTEMS.map((system) => (
                <td key={system}>{cell(scores[system])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <h3>{t.compare.falseAssumption(totals.correct_assumption)}</h3>
      <ul>
        {SYSTEMS.map((system) => (
          <li key={system}>
            <strong>{system}</strong>
            {lang === "fr" ? "\u00a0: " : ": "}
            {VERDICTS.filter((v) => scores[system].correct_assumption[v] > 0)
              .map((v) => `${t.bar[v].toLowerCase()} ${scores[system].correct_assumption[v]}`)
              .join(", ")}
          </li>
        ))}
      </ul>
      <p>
        {t.compare.points(
          number(100 / totals.questions, lang),
          number(100 / totals.answerable, lang),
          totals.questions,
          totals.answerable,
        )}{" "}
        {t.compare.time}
      </p>
      <p className="muted">
        {t.footer.runs} {date(results.runs["cite-or-abstain"].date, lang)}.
      </p>
    </section>
  );
}
