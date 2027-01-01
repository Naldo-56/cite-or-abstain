import { date, type Lang } from "../lib/format.ts";
import { TEXTS } from "../lib/i18n.ts";
import { REPOSITORY } from "../lib/links.ts";
import type { Results } from "../lib/types.ts";

export function Footer({ results, lang }: { results: Results; lang: Lang }) {
  const t = TEXTS[lang];
  const { source, model, embedding } = results;
  return (
    <footer>
      <p className="notice">{t.notice}</p>
      <h2>{t.footer.title}</h2>
      <dl>
        <dt>{t.footer.source}</dt>
        <dd>{source.credit}</dd>
        <dt>{t.footer.licence}</dt>
        <dd>{source.licence}</dd>
        <dt>{t.footer.address}</dt>
        <dd className="address">{source.download_url}</dd>
        <dt>{t.footer.file}</dt>
        <dd>{source.file_name}</dd>
        <dt>{t.footer.snapshot}</dt>
        <dd>{date(source.snapshot_date, lang)}</dd>
        <dt>{t.footer.answering}</dt>
        <dd>
          {model.name} ({model.version})
        </dd>
        <dt>{t.footer.embedding}</dt>
        <dd>
          {embedding.name} ({embedding.revision})
        </dd>
      </dl>
      <p>{t.footer.independent}</p>
      <p>
        {t.footer.code} <a href={REPOSITORY}>{t.footer.repository}</a>
      </p>
    </footer>
  );
}
