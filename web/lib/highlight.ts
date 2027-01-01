import type { Passage } from "./types.ts";

export type Range = [number, number];
export type Segment = { text: string; marked: boolean };

/** Cut a text at the given UTF-16 offsets. Ranges may overlap or run past the ends. */
export function segments(text: string, ranges: Range[]): Segment[] {
  const sorted = ranges
    .map(([start, end]): Range => [Math.max(0, start), Math.min(text.length, end)])
    .filter(([start, end]) => start < end)
    .sort((a, b) => a[0] - b[0]);
  const merged: Range[] = [];
  for (const [start, end] of sorted) {
    const last = merged.at(-1);
    if (last && start <= last[1]) last[1] = Math.max(last[1], end);
    else merged.push([start, end]);
  }
  const out: Segment[] = [];
  let at = 0;
  for (const [start, end] of merged) {
    if (start > at) out.push({ text: text.slice(at, start), marked: false });
    out.push({ text: text.slice(start, end), marked: true });
    at = end;
  }
  if (at < text.length) out.push({ text: text.slice(at), marked: false });
  return out;
}

// Close to what the quote check ignores, only to tell one highlighted range from another.
function loose(text: string): string {
  return text
    .normalize("NFKC")
    .toLowerCase()
    .replace(/[\u2018\u2019]/g, "'")
    .replace(/\s+/g, " ")
    .replace(/^[\s"'«»“”.…]+|[\s"'«»“”.…]+$/g, "");
}

/**
 * What to highlight for one quote. The data lists the quoted ranges of a passage without saying
 * which quote each one is, and joins those that overlap: keep the ranges that hold this quote.
 * A quote found only in the notice of the sheet has no range: nothing is marked in the text.
 */
export function highlight(
  passage: Passage,
  quote: string,
): { text: Range[]; notice: Range[]; fromNotice: boolean } {
  const wanted = loose(quote);
  const holding = passage.quoted.filter(([start, end]) =>
    loose(passage.text.slice(start, end)).includes(wanted),
  );
  if (holding.length > 0) return { text: holding, notice: [], fromNotice: false };
  const { notice } = passage;
  if (wanted && notice && loose(notice).includes(wanted) && !loose(passage.text).includes(wanted)) {
    const at = notice.indexOf(quote);
    return { text: [], notice: at < 0 ? [] : [[at, at + quote.length]], fromNotice: true };
  }
  return { text: passage.quoted, notice: [], fromNotice: false };
}
