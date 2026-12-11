import { TaskLink as Link } from '../../shared/ui/navigation/task-link';
import { sourceLabel } from '../../shared/ui/content/display-text';
import type { SourceRef } from '../../shared/api/resources/extractions';

export function Evidence({
  sources,
  originalText,
  runId,
}: {
  sources: SourceRef[];
  originalText: string;
  runId: string;
}) {
  const hasQuote = sources.some((source) => source.quote.trim().length > 0);
  return (
    <>
      {sources.length === 0 && <p className="evidence-warning">Источник не подтверждён</p>}
      <ul className="evidence-list">
        {sources.map((source, index) => (
          <li key={`${source.fragment_id}-${index}`}>
            {(source.status !== 'verified' || !source.quote.trim()) && (
              <p className="evidence-warning">Цитата не подтверждена исходным текстом.</p>
            )}
            {source.version_id && source.locator ? (
              <Link
                className="text-link"
                to={`/documents?version=${encodeURIComponent(source.version_id)}&fragment=${encodeURIComponent(source.fragment_id)}&run=${encodeURIComponent(runId)}`}
              >
                Источник · {sourceLabel(source)}
              </Link>
            ) : (
              <p className="notice">Подтверждающий фрагмент недоступен.</p>
            )}
            {source.quote.trim() && (
              <details>
                <summary>Оригинал цитаты</summary>
                <pre className="source-original">{source.quote}</pre>
                <details>
                  <summary>Технические сведения</summary>
                  <p className="version-meta">Версия {source.version_id}</p>
                  <p className="version-meta">SHA-256: {source.sha256}</p>
                </details>
              </details>
            )}
          </li>
        ))}
      </ul>
      {!hasQuote && (
        <details>
          <summary>Оригинал формулировки</summary>
          <pre className="source-original">{originalText}</pre>
        </details>
      )}
    </>
  );
}
