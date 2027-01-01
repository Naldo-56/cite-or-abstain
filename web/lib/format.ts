export type Lang = "fr" | "en";

const LOCALE: Record<Lang, string> = { fr: "fr-FR", en: "en-GB" };

export function percent(count: number, of: number, lang: Lang): string {
  if (of <= 0) return "—";
  const value = Math.round((count / of) * 100);
  return lang === "fr" ? `${value}\u00a0%` : `${value}%`;
}

export function number(value: number, lang: Lang, digits = 1): string {
  return new Intl.NumberFormat(LOCALE[lang], { maximumFractionDigits: digits }).format(value);
}

/** A date or date and time in ISO form, written out. Anything else is returned as it is. */
export function date(value: string, lang: Lang): string {
  const day = new Date(`${value.slice(0, 10)}T00:00:00Z`);
  if (Number.isNaN(day.getTime())) return value;
  const format = new Intl.DateTimeFormat(LOCALE[lang], { dateStyle: "long", timeZone: "UTC" });
  const text = format.format(day);
  // French writes the first day of a month as an ordinal.
  return lang === "fr" ? text.replace(/^1 /, "1er ") : text;
}
