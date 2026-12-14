import { useQueries } from '@tanstack/react-query';
import type { ProposalSource } from '../../api/generated/types.gen';
import { documentVersionOptions } from '../../api/queries/document-queries';
import { useTaskScope } from '../../api/scope/task-context';
import { displayText, displayTitle } from '../content/display-text';
import { ReadableContent } from '../content/readable-content';
import { groupSources } from './group-sources';
import { SourceGroupLabel } from './source-group-label';

type Props = { sources: ProposalSource[]; showQuotes?: boolean };

function pin(source: ProposalSource) {
  const params = new URLSearchParams(source.view_url?.split('?')[1]);
  const fragment_id = params.get('fragment') ?? '';
  const version_id = fragment_id ? (params.get('version') ?? '') : '';
  return { ...source, fragment_id, version_id };
}

// ProposalSource only pins a fragment URL. Resolve its document inside the task
// before sharing a label. A locator or quoted title is never an identity.
export function ArchitectureSources({ sources, showQuotes }: Props) {
  const scope = useTaskScope();
  const pins = sources.map(pin);
  const ids = [...new Set(pins.map((p) => p.version_id).filter(Boolean))];
  const versions = useQueries({ queries: ids.map((id) => documentVersionOptions(scope, id)) });
  const files = new Map(
    versions.flatMap(({ data }, index) =>
      data && data.task_id === scope.taskId && data.version_id === ids[index]
        ? [[data.version_id, data.file_id] as const]
        : [],
    ),
  );
  const groups = groupSources(pins.map((p) => ({ ...p, file_id: files.get(p.version_id) ?? '' })));
  return groups.map(([key, entries], groupIndex) => {
    const first = entries[0]!.source;
    return (
      <div key={key} className="architecture-sources">
        <strong>
          Источники · {groups.length > 1 && `№${groupIndex + 1} · `}
          {first.file_id ? (
            <SourceGroupLabel source={first} />
          ) : first.version_id ? (
            'Версия документа ' + first.version_id
          ) : (
            'Без привязки к документу'
          )}
        </strong>
        {entries.map(({ source, index }) => (
          <div key={index}>
            {showQuotes && source.quote && (
              <blockquote>
                <ReadableContent text={source.quote} />
              </blockquote>
            )}
            {source.view_url ? (
              <a
                href={scope.href(source.view_url)}
                target="_blank"
                rel="noreferrer"
                title={source.quote}
              >
                {showQuotes && 'Открыть источник · '}
                {displayText(source.locator)}
                {entries.length > 1 &&
                  ` · ${index + 1} · ${displayTitle(source.quote.replace(/\s+/gu, ' '), 'Фрагмент', 44)}`}
              </a>
            ) : (
              <span>{source.locator} · Нет ссылки на фрагмент</span>
            )}
          </div>
        ))}
      </div>
    );
  });
}
