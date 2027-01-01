export const REPOSITORY = "https://github.com/Naldo-56/cite-or-abstain";
// Some sheets for businesses are published on the site for individuals.
const OFFICIAL = ["https://entreprendre.service-public.gouv.fr/", "https://www.service-public.gouv.fr/"];

/** The address of a sheet, only when it is on an official site: the data is not trusted. */
export function officialUrl(url: string | undefined): string | null {
  return url && OFFICIAL.some((site) => url.startsWith(site)) ? url : null;
}
