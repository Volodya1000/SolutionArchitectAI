import { parsedDocumentOptions } from '../../../shared/api/queries/document-queries';
import { useQuery } from '@tanstack/react-query';
import { useEffect } from 'react';
import { useSearchParams } from 'react-router';
import {
  locatorText,
  parserWarningText,
  type ParsedDocument,
} from '../../../shared/api/resources/documents';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import {
  displayText,
  isMarkdownSeparator,
  parseCodedRow,
  sourceLabel,
} from '../../../shared/ui/content/display-text';
import { QueryError } from '../../../shared/ui/feedback/query-error';
import { OriginalText, ReadableContent } from '../../../shared/ui/content/readable-content';
import { TaskLink } from '../../../shared/ui/navigation/task-link';
import { useDocumentVersionLabel } from '../../../shared/ui/labels/use-document-version-label';
import { DiscussButton } from '../../clarifications';
import { BrdAddendums } from '../addendums/brd-addendums';
import { SourceTables } from './source-tables';
import { SourceReturnLink } from '../../../shared/ui/navigation/source-return';

function findFragment(parsed: ParsedDocument | undefined, fragmentId: string | null) {
  return parsed?.fragments.find((fragment) => fragment.fragment_id === fragmentId);
}

export function VersionViewer({
  versionId,
  fragmentId,
}: {
  versionId: string;
  fragmentId: string | null;
}) {
  const scope = useTaskScope();
  const { url } = scope;
  const [search] = useSearchParams();
  const { version, label } = useDocumentVersionLabel(versionId);
  const parsed = useQuery({
    ...parsedDocumentOptions(scope, versionId),
  });
  const addendums = version.data && <Addendums versionId={versionId} />;
  return (
    <section className="surface-card source-viewer" aria-label={label}>
      <SourceReturnLink fragmentText={findFragment(parsed.data, fragmentId)?.text} />
      <div className="section-heading">
        <h2>{label}</h2>
        <a
          className="text-link"
          href={url(`/document-versions/${encodeURIComponent(versionId)}/content`)}
          download
        >
          Скачать оригинал
        </a>
      </div>
      {version.data && (
        <details>
          <summary>Технические сведения об источнике</summary>
          <p className="version-meta">
            {version.data.mime_type} · {version.data.size.toLocaleString('ru-RU')} Б
            <br />
            Версия: {versionId}
            <br />
            SHA-256: {version.data.sha256}
          </p>
        </details>
      )}
      {parsed.isPending && <p role="status">Извлекаем сохранённый текст…</p>}
      {parsed.isError && (
        <QueryError
          error={parsed.error}
          retry={() => {
            void parsed.refetch();
          }}
        />
      )}
      {version.isError && (
        <QueryError
          error={version.error}
          retry={() => {
            void version.refetch();
          }}
        />
      )}
      {search.has('addendum') && addendums}
      {parsed.data && <SourceFragments parsed={parsed.data} fragmentId={fragmentId} />}
      {!search.has('addendum') && addendums}
    </section>
  );
}

function Addendums({ versionId }: { versionId: string }) {
  const [search] = useSearchParams();
  return (
    <details open={search.has('addendum')}>
      <summary>Дополнения архитектора</summary>
      <BrdAddendums versionId={versionId} />
    </details>
  );
}

function SourceFragments({
  parsed,
  fragmentId,
}: {
  parsed: ParsedDocument;
  fragmentId: string | null;
}) {
  const focused = findFragment(parsed, fragmentId);
  useEffect(() => {
    if (!fragmentId) return;
    if (sourceNavigationHasFocus()) return;
    const target = document.getElementById(`source-fragment-${fragmentId}`);
    document.scrollingElement?.scrollTo?.({ top: 0, behavior: 'instant' });
    target?.closest('.workspace-content')?.scrollTo?.({ top: 0, behavior: 'instant' });
    target?.focus({ preventScroll: true });
  }, [fragmentId, parsed]);
  return (
    <>
      {parsed.warnings.map((warning) => (
        <p className="notice evidence-warning" role="status" key={warning}>
          {parserWarningText(warning)}
        </p>
      ))}
      {fragmentId && !focused && (
        <p className="notice error-text" role="alert">
          Указанный фрагмент отсутствует в этой версии. Другой источник не подставляется.
        </p>
      )}
      {focused && <SourceFragment parsed={parsed} fragment={focused} selected />}
      {focused ? (
        <details className="document-context">
          <summary>Документ целиком</summary>
          <DocumentFragments parsed={parsed} exclude={focused.fragment_id} />
        </details>
      ) : (
        <DocumentFragments parsed={parsed} />
      )}
      <OriginalText text={parsed.text} label="Оригинал текста документа" />
    </>
  );
}

function sourceNavigationHasFocus() {
  const active = document.activeElement;
  return active && active !== document.body && active !== document.documentElement;
}

function DocumentFragments({ parsed, exclude }: { parsed: ParsedDocument; exclude?: string }) {
  const tables = parsed.structure?.tables ?? [];
  const fragments = parsed.fragments.filter(
    (fragment) =>
      fragment.fragment_id !== exclude &&
      fragment.locator.kind !== 'table_cell' &&
      !(
        fragment.locator.kind === 'lines' &&
        tables.some(
          (table) =>
            fragment.locator.start >= table.header_line && fragment.locator.start <= table.end_line,
        )
      ),
  );
  return (
    <>
      <SourceTables parsed={parsed} />
      <div className="source-fragments">
        {fragments.map((fragment) => (
          <SourceFragment key={fragment.fragment_id} parsed={parsed} fragment={fragment} />
        ))}
      </div>
    </>
  );
}

function SourceFragment({
  parsed,
  fragment,
  selected = false,
}: {
  parsed: ParsedDocument;
  fragment: ParsedDocument['fragments'][number];
  selected?: boolean;
}) {
  const [search] = useSearchParams();
  const label = fragmentLabel(fragment);
  const address = new URLSearchParams(search);
  address.set('version', parsed.version_id);
  address.set('fragment', fragment.fragment_id);
  return (
    <article
      id={`source-fragment-${fragment.fragment_id}`}
      tabIndex={-1}
      className={
        selected ? 'source-fragment selected-fragment' : 'source-fragment source-paragraph'
      }
      aria-label={locatorText(fragment.locator)}
    >
      <div className="fragment-locator">
        {selected ? label : <TaskLink to={`/documents?${address.toString()}`}>{label}</TaskLink>}
      </div>
      {isMarkdownSeparator(fragment.text) && <p>Строка-разделитель таблицы</p>}
      <ReadableContent
        text={fragment.text}
        showCode={parseCodedRow(fragment.text)?.code !== label}
      />
      {displayText(fragment.text) !== fragment.text && (
        <OriginalText text={fragment.text} label="Оригинал фрагмента" />
      )}
      {selected && !isMarkdownSeparator(fragment.text) && (
        <DiscussButton
          subject={{
            kind: 'source',
            version_id: parsed.version_id,
            fragment_id: fragment.fragment_id,
            analysis_id: search.get('run'),
          }}
        />
      )}
      {selected && <FragmentTechnicalDetails fragment={fragment} />}
    </article>
  );
}

function fragmentLabel(fragment: ParsedDocument['fragments'][number]): string {
  if (fragment.locator.kind === 'page' && !parseCodedRow(fragment.text))
    return locatorText(fragment.locator);
  return sourceLabel({ quote: fragment.text, locator: fragment.locator });
}

function FragmentTechnicalDetails({ fragment }: { fragment: ParsedDocument['fragments'][number] }) {
  return (
    <details className="notice fragment-identity">
      <summary>Технические сведения фрагмента</summary>
      <dl>
        <dt>Идентификатор</dt>
        <dd>
          <code>{fragment.fragment_id}</code>
        </dd>
        {fragment.locator.path && (
          <>
            <dt>Путь парсера</dt>
            <dd>
              <code>{fragment.locator.path}</code>
            </dd>
          </>
        )}
      </dl>
    </details>
  );
}
