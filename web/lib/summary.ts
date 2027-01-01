import type { Lang } from "./format.ts";
import type { Results } from "./types.ts";

type Scores = Results["scores"];

function compare(ours: number, theirs: number, noun: string, outOf: number, lang: Lang): string {
  if (lang === "fr") {
    if (ours === theirs) return `autant de ${noun} (${ours} chacun, sur ${outOf})`;
    const more = ours > theirs ? "plus" : "moins";
    return `${more} de ${noun} (${ours} contre ${theirs}, sur ${outOf})`;
  }
  if (ours === theirs) return `as many ${noun} (${ours} each, out of ${outOf})`;
  const more = ours > theirs ? "more" : "fewer";
  return `${more} ${noun} (${ours} against ${theirs}, out of ${outOf})`;
}

/** The result in one sentence. It only states which count is higher, so it holds for any scores. */
export function summary(scores: Scores, totals: Results["totals"], lang: Lang): string {
  const ours = scores["cite-or-abstain"];
  const theirs = scores["basic-rag"];
  const nouns =
    lang === "fr"
      ? ["réponses justes", "réponses fausses", "refus inutiles"]
      : ["correct answers", "wrong answers", "needless refusals"];
  const [correct, wrong, refusals] = [
    compare(ours.answerable.correct, theirs.answerable.correct, nouns[0]!, totals.answerable, lang),
    compare(ours.all.wrong, theirs.all.wrong, nouns[1]!, totals.questions, lang),
    compare(
      ours.answerable.abstained,
      theirs.answerable.abstained,
      nouns[2]!,
      totals.answerable,
      lang,
    ),
  ];
  return lang === "fr"
    ? `Comparé à « basic-rag » (recherche dans les fiches puis réponse, sans contrôle), cite-or-abstain donne ${correct}, ${wrong} et ${refusals}.`
    : `Compared with “basic-rag” (search the sheets, then answer, with no checks), cite-or-abstain gives ${correct}, ${wrong} and ${refusals}.`;
}
