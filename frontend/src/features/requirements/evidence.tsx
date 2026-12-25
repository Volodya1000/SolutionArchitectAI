import { CitationLink } from './citation-link';
import { displayTitle, sameDisplayText, sourceLabel } from '../../shared/ui/content/display-text';
import { SourceGroupLabel } from '../../shared/ui/labels/source-group-label';
import { groupSources } from '../../shared/ui/labels/group-sources';
import type { SourceRef } from '../../shared/api/resources/extractions';

function citationLabel(source: SourceRef, index: number, count: number) {
  if (source.locator?.kind === 'lines') return count > 1 ? `Цитата ${index + 1}` : 'Открыть цитату';
  const label = 'Открыть цитату · ' + sourceLabel(source);
  return count > 1 ? label + ' · ' + displayTitle(source.quote, 'Фрагмент', 80) : label;
}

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
                  <CitationLink
                    versionId={source.version_id}
                    source={source}
                    selection={{ id: requirementId, label: requirementText }}
                    runId={runId}
                  >
                    {citationLabel(source, index, sources.length)}
                  </CitationLink>
                ) : (
                  <>
                    <p className="notice">
                      Подтверждающий фрагмент недоступен: нет привязки к версии или месту в
                      документе.
                    </p>
                    {source.quote.trim() && !sameDisplayText(source.quote, requirementText) && (
                      <pre className="source-original">{source.quote}</pre>
                    )}
                  </>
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
      {!sameDisplayText(originalText, requirementText) &&
        !sources.some((source) => source.quote === originalText) && (
          <details>
            <summary>Оригинал формулировки</summary>
            <pre className="source-original">{originalText}</pre>
          </details>
        )}
    </>
  );
}
