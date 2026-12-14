import { SourceGroupLabel } from '../../shared/ui/labels/source-group-label';
import { groupSources } from '../../shared/ui/labels/group-sources';
import { requirementLabel } from '../../shared/ui/labels/resource-labels';
import { useEffect, useRef } from 'react';
import { useLocation, useSearchParams } from 'react-router';
import {
  categories,
  categorySchema,
  type Category,
  type Requirement,
} from '../../shared/api/resources/extractions';
import { RequirementTable } from './requirement-table';
import type { Decision, Question } from '../../shared/api/resources/clarifications';
import { resultLocation } from './result-location';

export function ExtractionResult({
  candidates,
  runId,
  questions = [],
  decisions = [],
}: {
  candidates: Requirement[];
  runId: string;
  questions?: Question[];
  decisions?: Decision[];
}) {
  const { category, query, input, requirements, selected, requested, update } =
    useRegisterFilter(candidates);
  return (
    <section className="surface-card requirement-register" aria-label="Реестр требований">
      <p className="notice">Формулировки модели требуют проверки по исходным цитатам.</p>
      <div className="register-toolbar">
        <div className="register-kinds" aria-label="Вид требований">
          {(['all', 'functional', 'non_functional'] as const).map((kind) => (
            <button
              key={kind}
              type="button"
              aria-pressed={category === kind}
              onClick={() => update('category', kind)}
            >
              {kind === 'all' ? 'Все' : categories[kind]}{' '}
              <span>
                {candidates.filter((item) => kind === 'all' || item.category === kind).length}
              </span>
            </button>
          ))}
        </div>
        <label className="register-search">
          <span className="sr-only">
            Поиск требований в активной категории:{' '}
            {category === 'all' ? 'Все' : categories[category]}
          </span>
          <input
            ref={input}
            type="search"
            value={query}
            placeholder="Поиск по ID, названию или тексту"
            onChange={(event) => update('q', event.target.value)}
          />
        </label>
        <label className="field-label">
          Другие категории
          <select
            value={otherCategory(category)}
            onChange={(event) => update('category', event.target.value)}
          >
            <option value="" disabled>
              Выбрать категорию
            </option>
            {Object.entries(categories)
              .filter(([value]) => value !== 'functional' && value !== 'non_functional')
              .map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
          </select>
        </label>
        <RegisterSources candidates={candidates} />
        <span className="notice" role="status">
          Кандидатов: {requirements.length}
        </span>
      </div>
      {requested && !selected && (
        <p role="alert" className="notice error-text">
          Требование не найдено в выбранном анализе.
        </p>
      )}
      {selected && !requirements.some((item) => item.id === selected.id) && (
        <p role="alert">
          Выбранное требование скрыто поиском.{' '}
          <button type="button" onClick={() => update('q', '')}>
            Сбросить поиск
          </button>
        </p>
      )}
      {requirements.length === 0 && query.trim() ? (
        <p role="status" className="notice">
          В этой вкладке совпадений нет.{' '}
          <button type="button" onClick={() => update('q', '')}>
            Сбросить поиск
          </button>
        </p>
      ) : (
        <RequirementTable
          requirements={requirements}
          allRequirements={candidates}
          runId={runId}
          questions={questions}
          decisions={decisions}
        />
      )}
    </section>
  );
}

function useRegisterFilter(candidates: Requirement[]) {
  const [search, setSearch] = useSearchParams();
  const location = useLocation();
  const { targetId } = resultLocation(search, location.hash);
  const requested = targetId?.startsWith('requirement-')
    ? targetId.slice('requirement-'.length)
    : null;
  const selected = candidates.find((item) => item.id === requested);
  const parsed = categorySchema.safeParse(search.get('category'));
  const category: Category | 'all' =
    search.get('category') === 'all'
      ? 'all'
      : (selected?.category ?? (parsed.success ? parsed.data : 'all'));
  const query = search.get('q') ?? '';
  const input = useRef<HTMLInputElement>(null);
  const requirements = candidates.filter(
    (item, index) =>
      (category === 'all' || item.category === category) &&
      `${requirementLabel(item, index)} ${item.normalized_text} ${item.original_text} ${item.id}`
        .toLocaleLowerCase('ru-RU')
        .includes(query.trim().toLocaleLowerCase('ru-RU')),
  );
  function update(name: string, value: string) {
    const next = new URLSearchParams(search);
    next.delete('requirement');
    next.set(name, value);
    void setSearch(next, { replace: name === 'q' });
  }
  useEffect(() => {
    function focusSearch(event: KeyboardEvent) {
      const target = event.target;
      if (
        event.key !== '/' ||
        event.ctrlKey ||
        event.metaKey ||
        event.altKey ||
        (target instanceof HTMLElement &&
          (target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)))
      )
        return;
      event.preventDefault();
      input.current?.focus();
    }
    document.addEventListener('keydown', focusSearch);
    return () => document.removeEventListener('keydown', focusSearch);
  }, []);
  return { category, query, input, requirements, selected, requested, update };
}

function otherCategory(category: Category | 'all') {
  return ['all', 'functional', 'non_functional'].includes(category) ? '' : category;
}

function RegisterSources({ candidates }: { candidates: Requirement[] }) {
  const sourceGroups = groupSources(candidates.flatMap((item) => item.sources));
  return (
    <>
      {sourceGroups.length === 1 ? (
        <span className="register-sources">
          Источники · <SourceGroupLabel source={sourceGroups[0]![1][0]!.source} />
        </span>
      ) : (
        <details className="register-sources">
          <summary>Источники ({sourceGroups.length})</summary>
          {sourceGroups.map(([key, entries], groupIndex) => (
            <p key={key}>
              {groupIndex + 1} · <SourceGroupLabel source={entries[0]!.source} />
            </p>
          ))}
        </details>
      )}
    </>
  );
}
