export const REPOSITORY = "https://github.com/Naldo-56/cite-or-abstain";
const OFFICIAL = "https://entreprendre.service-public.gouv.fr/";

/** The address of a sheet, only when it is on the official site: the data is not trusted. */
export function officialUrl(url: string | undefined): string | null {
  return url?.startsWith(OFFICIAL) ? url : null;
}
