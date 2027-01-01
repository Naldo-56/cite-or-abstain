"use client";

import { useEffect, useRef, useState } from "react";
import { changedSheets } from "../lib/changes.ts";
import { FILTERS, filterQuestions, fromHash, type Filter } from "../lib/filters.ts";
import { date, type Lang } from "../lib/format.ts";
import { TEXTS } from "../lib/i18n.ts";
import { SYSTEMS, type Changes, type Results } from "../lib/types.ts";
import { AnswerColumn, verdictClass, verdictLabel } from "./Answer.tsx";
import { Review } from "./Review.tsx";
import { SheetLink } from "./Sheet.tsx";

type Props = {
  questions: Results["questions"];
  sheets: Results["sheets"];
  review: Results["review"]["kind"];
  changes: Changes | null;
  lang: Lang;
};

export function Explorer({ questions, sheets, review, changes, lang }: Props) {
  const t = TEXTS[lang];
  const [filter, setFilter] = useState<Filter>("all");
  const [selected, setSelected] = useState(questions[0]?.id);
  // Counts the choices made in the address, to move to the question after it is drawn.
  const [jumps, setJumps] = useState(0);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    const read = () => {
      const named = fromHash(window.location.hash, questions);
      if (!named) return;
      setSelected(named.id);
      setJumps((n) => n + 1);
    };
    read();
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, [questions]);

  useEffect(() => {
    if (jumps === 0) return;
    heading.current?.focus({ preventScroll: true });
    heading.current?.closest("article")?.scrollIntoView();
  }, [jumps]);

  const shown = filterQuestions(questions, filter);
  const question = questions.find((q) => q.id === selected);
  const changed = question && changedSheets(question, changes);

  return (
    <section aria-labelledby="explore">
      <h2 id="explore">{t.explore.title(questions.length)}</h2>
      <Review kind={review} lang={lang} />
      <p>{t.explore.intro}</p>
      <noscript>
        <p>{t.explore.noscript}</p>
      </noscript>
      <p className="filter">
        <label htmlFor="filter">{t.explore.filter}</label>
        <select id="filter" value={filter} onChange={(e) => setFilter(e.target.value as Filter)}>
          {FILTERS.map((value) => (
            <option key={value} value={value}>
              {t.explore.filters[value]}
            </option>
          ))}
        </select>
        <span role="status" className="muted">
          {shown.length === 0 ? t.explore.none : t.explore.shown(shown.length)}
        </span>
      </p>
      {shown.length > 0 && (
        <nav aria-label={t.explore.list}>
          <ul className="questions">
            {shown.map((q) => (
              <li key={q.id}>
                <a href={`#${q.id}`} aria-current={q.id === selected ? "true" : undefined}>
                  <span className="id">{q.id}</span>
                  <span lang="fr" className="text">
                    {q.question}
                  </span>
                  <span className={verdictClass(q, "cite-or-abstain")}>
                    {verdictLabel(q, "cite-or-abstain", lang)}
                  </span>
                </a>
              </li>
            ))}
          </ul>
        </nav>
      )}
      {question && (
        <article id={question.id} key={question.id} className="question">
          <p className="muted">
            {question.id} · {t.types[question.type] ?? question.type}
          </p>
          <h3 ref={heading} tabIndex={-1} lang="fr">
            {question.question}
          </h3>
          <p>
            <span className="label">{t.explore.expected}</span> {t.expected[question.expected]}.{" "}
            {question.depends_on_case && t.explore.depends}
          </p>
          {changed && changed.changed.length + changed.missing.length > 0 && (
            <div className="changed">
              <p>{t.explore.changed(date(changes!.checked_at, lang))}</p>
              {(["changed", "missing"] as const).map(
                (kind) =>
                  changed[kind].length > 0 && (
                    <p key={kind}>
                      <span className="label">
                        {kind === "changed" ? t.explore.changedSheets : t.explore.missingSheets}
                      </span>{" "}
                      {changed[kind].join(", ")}
                    </p>
                  ),
              )}
            </div>
          )}
          {question.facts.length > 0 && (
            <>
              <h4>{t.explore.facts}</h4>
              <ul lang="fr">
                {question.facts.map((fact) => (
                  <li key={fact}>{fact}</li>
                ))}
              </ul>
            </>
          )}
          {question.official.length > 0 && (
            <>
              <h4>{t.explore.official}</h4>
              {question.official.map((o, i) => (
                <div key={i} className="statement">
                  <blockquote lang="fr">{o.quote}</blockquote>
                  {o.conditions.length > 0 && (
                    <p>
                      <span className="label">{t.explore.conditions}</span>{" "}
                      <span lang="fr">{o.conditions.join(" · ")}</span>
                    </p>
                  )}
                  <p>
                    <SheetLink id={o.sheet} sheets={sheets} lang={lang} />
                  </p>
                </div>
              ))}
            </>
          )}
          <div className="answers">
            {SYSTEMS.map((system) => (
              <AnswerColumn
                key={system}
                question={question}
                system={system}
                sheets={sheets}
                lang={lang}
              />
            ))}
          </div>
        </article>
      )}
    </section>
  );
}
