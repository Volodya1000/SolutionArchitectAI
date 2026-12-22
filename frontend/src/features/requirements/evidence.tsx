import { SourceLink } from '../../shared/ui/navigation/source-return';
import { displayTitle, sourceLabel } from '../../shared/ui/content/display-text';
import { SourceGroupLabel } from '../../shared/ui/labels/source-group-label';
import { groupSources } from '../../shared/ui/labels/group-sources';
import type { SourceRef } from '../../shared/api/resources/extractions';

export function Evidence({
  sources,
  showGroupLabel = true,
  originalText,
  runId,
  requirementId,
  requirementText,
}: {
  sources: SourceRef[];
  showGroupLabel?: boolean;
  originalText: string;
  runId: string;
  requirementId: string;
  requirementText: string;
}) {
  const citations = (
    <>
      {groupSources(sources).map(([key, entries], groupIndex) => (
        <div key={key} className="source-group">
          {showGroupLabel && (
            <p className="notice">
              Источники · {groupIndex + 1} · <SourceGroupLabel source={entries[0]!.source} />
            </p>
          )}
          <ul className="evidence-list">
            {entries.map(({ source, index }) => (
              <li key={`${source.fragment_id}-${index}`}>
                {(source.status !== 'verified' || !source.quote.trim()) && (
                  <p className="evidence-warning">Цитата не подтверждена исходным текстом.</p>
                )}
                {source.version_id && source.locator ? (
                  <SourceLink
                    to={`/documents?version=${encodeURIComponent(source.version_id)}&fragment=${encodeURIComponent(source.fragment_id)}&run=${encodeURIComponent(runId)}`}
                    selection={{ id: requirementId, label: requirementText }}
                    runId={runId}
                  >
                    Открыть цитату
                    {!/^Строк/iu.test(sourceLabel(source)) && <> · {sourceLabel(source)}</>}
                    {sources.length > 1 && <> · {displayTitle(source.quote, 'Фрагмент', 80)}</>}
                  </SourceLink>
                ) : (
                  <p className="notice">
                    Подтверждающий фрагмент недоступен: нет привязки к версии или месту в документе.
                  </p>
                )}
                {source.quote.trim() && (
                  <details>
                    <summary>Оригинал цитаты</summary>
                    <pre className="source-original">{source.quote}</pre>
                    <details>
                      <summary>Технические сведения</summary>
                      <p className="version-meta">
                        {sourceLabel(source)} · Версия {source.version_id} · SHA-256:{' '}
                        {source.sha256}
                      </p>
                    </details>
                  </details>
                )}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </>
  );
  return (
    <>
      {sources.length === 0 && (
        <p className="evidence-warning">
          Источник не подтверждён: у требования нет привязанных фрагментов.
        </p>
      )}
      {sources.length > 1 &&
        sources.some((source) => source.status !== 'verified' || !source.quote.trim()) && (
          <p className="evidence-warning">
            Есть неподтверждённые цитаты. Проверьте исходный текст.
          </p>
        )}
      {sources.length > 1 ? (
        <details>
          <summary>Цитаты ({sources.length})</summary>
          {citations}
        </details>
      ) : (
        citations
      )}
      {!sources.some((source) => source.quote === originalText) && (
        <details>
          <summary>Оригинал формулировки</summary>
          <pre className="source-original">{originalText}</pre>
        </details>
      )}
    </>
  );
}
