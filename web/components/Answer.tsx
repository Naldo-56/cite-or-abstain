import type { Lang } from "../lib/format.ts";
import { highlight, segments, type Range } from "../lib/highlight.ts";
import { TEXTS } from "../lib/i18n.ts";
import type { Answer, Passage, Question, Results, System } from "../lib/types.ts";
import { SheetLink } from "./Sheet.tsx";

type Shared = { sheets: Results["sheets"]; lang: Lang };

function Marked({ text, ranges }: { text: string; ranges: Range[] }) {
  return segments(text, ranges).map((s, i) =>
    s.marked ? <mark key={i}>{s.text}</mark> : <span key={i}>{s.text}</span>,
  );
}

function Source({
  passage,
  quote,
  open,
  sheets,
  lang,
}: Shared & { passage: Passage; quote: string | null; open: boolean }) {
  const t = TEXTS[lang].explore;
  const ranges =
    quote === null ? { text: [], notice: [], fromNotice: false } : highlight(passage, quote);
  return (
    <div className="source">
      {passage.path.length > 0 && (
        <p>
          <span className="label">{t.section}</span> <span lang="fr">{passage.path.join(" › ")}</span>
        </p>
      )}
      {passage.conditions.length > 0 && (
        <p>
          <span className="label">{t.conditions}</span>{" "}
          <span lang="fr">{passage.conditions.join(" · ")}</span>
        </p>
      )}
      {passage.notice && (
        <p className="sheet-notice">
          <span className="label">{t.sheetNotice}</span>{" "}
          <span lang="fr">
            <Marked text={passage.notice} ranges={ranges.notice} />
          </span>
        </p>
      )}
      {ranges.fromNotice && <p>{t.fromNotice}</p>}
      <details open={open}>
        <summary>{t.seePassage}</summary>
        <p className="passage" lang="fr">
          <Marked text={passage.text} ranges={ranges.text} />
        </p>
      </details>
      <p>
        <SheetLink id={passage.sheet} sheets={sheets} lang={lang} />
      </p>
    </div>
  );
}

export function verdictLabel(question: Question, system: System, lang: Lang): string {
  const t = TEXTS[lang];
  const { verdict } = question.answers[system];
  if (verdict !== "abstained") return t.verdict[verdict];
  return question.expected === "abstain" ? t.expectedRefusal : t.needlessRefusal;
}

export function verdictClass(question: Question, system: System): string {
  const { verdict } = question.answers[system];
  const right = verdict === "correct" || (verdict === "abstained" && question.expected === "abstain");
  return right ? "tag tag-right" : verdict === "partial" ? "tag tag-partial" : "tag tag-wrong";
}

export function reasonText(code: string, lang: Lang): string {
  return TEXTS[lang].reasons[code] ?? TEXTS[lang].unknownReason(code);
}

/** Why the checks removed a statement, in plain words. */
export function rejectedText(status: string, figures: string[], lang: Lang): string {
  const t = TEXTS[lang];
  const why: string[] = [];
  if (status !== "ok") why.push(t.quoteStatus[status] ?? t.unknownReason(status));
  if (figures.length > 0) why.push(t.figures(figures.join(", ")));
  return why.join(" ");
}

export function AnswerColumn({
  question,
  system,
  sheets,
  lang,
}: Shared & { question: Question; system: System }) {
  const t = TEXTS[lang].explore;
  const answer: Answer = question.answers[system];
  const passage = (index: number | null) => (index === null ? undefined : answer.passages[index]);
  const refused = answer.verdict === "abstained" || answer.verdict === "error";
  return (
    <div className="answer">
      <h4>{system}</h4>
      <p className={verdictClass(question, system)}>{verdictLabel(question, system, lang)}</p>
      {answer.note && (
        <p>
          <span className="label">{t.note}</span> <span lang="fr">{answer.note}</span>
        </p>
      )}
      {answer.reason && (
        <p>
          <span className="label">{t.reason}</span> {reasonText(answer.reason, lang)}
        </p>
      )}
      {answer.statements.length > 0 && (
        <>
          <h5>{t.statements}</h5>
          {answer.statements.map((s, i) => {
            const source = passage(s.passage);
            return (
              <div key={i} className="statement">
                <p lang="fr">{s.text}</p>
                {s.quote === null ? (
                  <p className="muted">{t.noQuote}</p>
                ) : (
                  <>
                    <blockquote lang="fr">{s.quote}</blockquote>
                    {s.found === false && <p className="problem">{t.notFound}</p>}
                    <p className={s.support === "no" ? "problem" : "muted"}>
                      {s.support ? t.support[s.support] : t.unjudged}
                      {s.support_note && <span lang="fr"> {s.support_note}</span>}
                    </p>
                  </>
                )}
                {source && (
                  <Source
                    passage={source}
                    quote={s.found === false ? null : s.quote}
                    open={i === 0}
                    sheets={sheets}
                    lang={lang}
                  />
                )}
              </div>
            );
          })}
        </>
      )}
      {answer.rejected.length > 0 && (
        <>
          <h5>{t.rejected}</h5>
          {answer.rejected.map((r, i) => {
            const source = passage(r.passage);
            return (
              <div key={i} className="statement removed">
                <p lang="fr">{r.text}</p>
                {r.quote && <blockquote lang="fr">{r.quote}</blockquote>}
                <p className="problem">
                  <span className="label">{t.why}</span>{" "}
                  {rejectedText(r.quote_status, r.missing_figures, lang)}
                </p>
                {source && (
                  <Source
                    passage={source}
                    quote={r.quote_status === "ok" ? r.quote : null}
                    open={false}
                    sheets={sheets}
                    lang={lang}
                  />
                )}
              </div>
            );
          })}
        </>
      )}
      {refused && answer.closest.length > 0 && (
        <>
          <h5>{t.closest}</h5>
          <ul>
            {answer.closest.map((id) => (
              <li key={id}>
                <SheetLink id={id} sheets={sheets} lang={lang} />
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
