import { useReturnPoint } from '../../../shared/ui/navigation/use-return-point';
import { parsedDocumentOptions } from '../../../shared/api/queries/document-queries';
import { sameDisplayText, sourceLabel } from '../../../shared/ui/content/display-text';
import { OriginalText, ReadableContent } from '../../../shared/ui/content/readable-content';
import { useQuery } from '@tanstack/react-query';
import { TaskLink as Link } from '../../../shared/ui/navigation/task-link';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { type Requirement, type SourceRef } from '../../../shared/api/resources/extractions';
import { QueryError } from '../../../shared/ui/feedback/query-error';

export function RequirementSubject({
  runId,
  requirementId,
  requirements,
}: {
  runId: string;
  requirementId: string;
  requirements: Requirement[];
}) {
  const requirement = requirements.find((item) => item.id === requirementId);
  if (!requirement)
    return (
      <p className="notice error-text" role="alert">
        Требование недоступно в закреплённом анализе. Другой результат не подставляется.
      </p>
    );
  return (
    <section className="discussion-requirement" aria-label="Требование обсуждения">
      <h2>Требование</h2>
      <ReadableContent text={requirement.normalized_text} />
      {!requirement.sources.some((source) => source.quote.trim()) && (
        <OriginalText text={requirement.original_text} label="Оригинал формулировки" />
      )}
      {requirement.sources.map((source, index) => (
        <PinnedSource
          key={`${source.fragment_id}:${index}`}
          source={source}
          runId={runId}
          displayedText={requirement.normalized_text}
        />
      ))}
    </section>
  );
}

export function SourceSubject({
  versionId,
  fragmentId,
  runId,
}: {
  versionId: string;
  fragmentId: string;
  runId: string | null;
}) {
  const scope = useTaskScope();
  const query = useQuery({
    ...parsedDocumentOptions(scope, versionId),
  });
  if (query.isError && !query.data)
    return (
      <QueryError
        error={query.error}
        retry={() => {
          void query.refetch();
        }}
      />
    );
  if (!query.data) return <p role="status">Загружаем закреплённый фрагмент…</p>;
  const fragment = query.data.fragments.find((item) => item.fragment_id === fragmentId);
  if (!fragment)
    return (
      <p className="notice error-text" role="alert">
        Указанный фрагмент отсутствует в закреплённой версии. Другой источник не подставляется.
      </p>
    );
  const source: SourceRef = {
    file_id: query.data.file_id,
    version_id: versionId,
    fragment_id: fragmentId,
    sha256: query.data.sha256,
    locator: fragment.locator,
    quote: fragment.text,
    status: 'verified',
    reason: null,
  };
  return (
    <section aria-label="Фрагмент обсуждения">
      {query.isError && (
        <QueryError
          error={query.error}
          retry={() => {
            void query.refetch();
          }}
        />
      )}
      <h2>Фрагмент источника</h2>
      <PinnedSource source={source} runId={runId} />
    </section>
  );
}

export function PinnedSource({
  source,
  runId,
  displayedText,
  returnId,
  linkLabel,
}: {
  source: SourceRef;
  runId: string | null;
  displayedText?: string;
  returnId?: string;
  linkLabel?: string;
}) {
  const query = new URLSearchParams({
    version: source.version_id ?? '',
    fragment: source.fragment_id,
  });
  if (runId) query.set('run', runId);
  const { ref, remember } = useReturnPoint<HTMLAnchorElement>(returnId + query.toString());
  return (
    <article className="discussion-source">
      {(!displayedText || !sameDisplayText(source.quote, displayedText)) && (
        <ReadableContent text={source.quote} />
      )}
      <OriginalText text={source.quote} label="Оригинал цитаты" />
      {source.version_id && source.locator ? (
        <Link
          className="text-link"
          ref={ref}
          onClick={returnId ? remember : undefined}
          to={`/documents?${query.toString()}`}
        >
          {linkLabel ?? `Источник · ${sourceLabel(source)}`}
        </Link>
      ) : (
        <p className="notice">Адресуемый источник недоступен.</p>
      )}
      <details>
        <summary>Технические сведения источника</summary>
        <p className="version-meta">
          Версия {source.version_id} · Фрагмент {source.fragment_id}
          <br />
          SHA-256: {source.sha256}
        </p>
      </details>
      {source.status !== 'verified' && (
        <p className="notice evidence-warning">Цитата не подтверждена исходным текстом.</p>
      )}
    </article>
  );
}
