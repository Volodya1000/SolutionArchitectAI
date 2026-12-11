import { useState } from 'react';
import type { EvidenceDraft } from './evidence-state';
import type { CheckEvidenceSource, CheckSubject } from '../../shared/api/resources/formal-checks';
import { displayText } from '../../shared/ui/content/display-text';
import { ReadableContent } from '../../shared/ui/content/readable-content';

export function EvidenceFields({
  subjects,
  sources,
  draft,
  update,
}: {
  subjects: CheckSubject[];
  sources: CheckEvidenceSource[];
  draft: EvidenceDraft;
  update: (values: Partial<EvidenceDraft>) => void;
}) {
  const [search, setSearch] = useState('');
  const visible = subjects.filter((item) =>
    item.name.toLocaleLowerCase('ru-RU').includes(search.toLocaleLowerCase('ru-RU')),
  );
  return (
    <>
      <label>
        Объекты и связи
        <input
          type="search"
          aria-label="Найти объект или связь"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder="Поиск по имени"
        />
      </label>
      <div
        className="formal-subject-picker"
        role="group"
        aria-label="Область ручного подтверждения"
      >
        {visible.map((subject) => {
          const key = `${subject.kind}:${subject.id}`;
          return (
            <label className="formal-checkbox" key={key}>
              <input
                type="checkbox"
                checked={draft.subjects.includes(key)}
                onChange={(event) =>
                  update({ subjects: toggle(draft.subjects, key, event.target.checked) })
                }
              />
              <span>
                {subject.kind === 'object' ? 'Объект' : 'Связь'} · {displayText(subject.name)} ·
                редакция {subject.revision}
              </span>
            </label>
          );
        })}
        {visible.length === 0 && (
          <p className="formal-muted">Нет объектов или связей по выбранному имени.</p>
        )}
      </div>
      <label>
        Основание подтверждения
        <textarea
          rows={4}
          maxLength={4000}
          value={draft.basis}
          onChange={(event) => update({ basis: event.target.value })}
          placeholder="Что проверено, каким способом и почему выбранная область покрывает условие"
        />
      </label>
      <h3>Источник подтверждения</h3>
      {sources.length === 0 && (
        <p className="formal-muted">
          Нет доступного источника. Подтверждение без основания не сохраняется.
        </p>
      )}
      {sources.map((entry) => (
        <div className="formal-source-choice" key={entry.pin.id}>
          <label className="formal-checkbox">
            <input
              type="checkbox"
              checked={draft.sources.includes(entry.pin.id)}
              onChange={(event) =>
                update({ sources: toggle(draft.sources, entry.pin.id, event.target.checked) })
              }
            />
            <span>
              {displayText(entry.pin.original_name ?? entry.source.locator)} ·{' '}
              {displayText(entry.source.locator)}
            </span>
          </label>
          {entry.source.quote && (
            <details>
              <summary>Цитата источника</summary>
              <ReadableContent text={entry.source.quote} />
            </details>
          )}
        </div>
      ))}
    </>
  );
}

function toggle(values: string[], value: string, selected: boolean): string[] {
  return selected ? [...values, value] : values.filter((item) => item !== value);
}
