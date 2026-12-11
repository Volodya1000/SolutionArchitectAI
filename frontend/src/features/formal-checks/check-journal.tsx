import type { CheckJournal, CheckRow } from '../../shared/api/resources/formal-checks';
import { Button } from '../../shared/ui/button';
import { displayText } from '../../shared/ui/content/display-text';
import { CheckSubjects } from './check-evidence';
import { CheckStatus } from './check-status';
import type { useFormalChecks } from './check-state';

type Props = { journal: CheckJournal; state: ReturnType<typeof useFormalChecks> };
const categories: Readonly<Record<CheckRow['category'], string>> = {
  structure: 'Структура модели',
  topology: 'Топология',
  declared_rule: 'Формальное правило',
  requirement: 'Требование',
  source: 'Источник',
};

export function SignificantChecks({ journal, state }: Props) {
  const issues = journal.results.filter(
    (row) =>
      row.outcome === 'violation' || row.outcome === 'not_checked' || row.freshness === 'stale',
  );
  return (
    <section className="formal-card" aria-labelledby="formal-issues-title">
      <h2 id="formal-issues-title">Замечания и непроверенные условия</h2>
      {issues.length === 0 ? (
        <p className="formal-muted">
          В этом журнале нет формальных замечаний. Ручное покрытие и риски показаны отдельно.
        </p>
      ) : (
        issues.slice(0, 6).map((row) => (
          <article className="formal-check-card" key={row.id}>
            <div className="formal-card-heading">
              <h3>{displayText(row.title)}</h3>
              <CheckStatus outcome={row.outcome} stale={row.freshness === 'stale'} />
            </div>
            <p>{displayText(row.details)}</p>
            <CheckSubjects subjects={row.subjects} />
            <Button variant="outline" onClick={() => state.select({ check: row.id })}>
              Открыть проверку · {displayText(row.title)}
            </Button>
          </article>
        ))
      )}
      {issues.length > 6 && (
        <Button
          variant="ghost"
          onClick={() => state.select({ journal: '1', outcome: 'all', category: 'all' })}
        >
          Открыть остальные замечания в полном журнале
        </Button>
      )}
    </section>
  );
}

export function FullCheckJournal({ journal, state }: Props) {
  const outcome = state.search.get('outcome') ?? 'all';
  const category = state.search.get('category') ?? 'all';
  const rows = journal.results.filter(
    (row) => matchesOutcome(row, outcome) && (category === 'all' || row.category === category),
  );
  const open = state.search.get('journal') === '1';
  return (
    <details className="formal-card formal-full-journal" open={open}>
      <summary
        onClick={(event) => {
          event.preventDefault();
          state.select({ journal: open ? undefined : '1' });
        }}
      >
        Полный журнал проверок ({journal.results.length})
      </summary>
      <div className="formal-filter-bar">
        <label className="formal-filter">
          Результат
          <select
            value={outcome}
            onChange={(event) => state.select({ outcome: event.target.value })}
          >
            <option value="all">Все результаты</option>
            <option value="violation">Нарушения</option>
            <option value="not_checked">Не проверено</option>
            <option value="passed">Пройдено</option>
            <option value="not_applicable">Не применимо</option>
            <option value="stale">Основание устарело</option>
          </select>
        </label>
        <label className="formal-filter">
          Область проверки
          <select
            value={category}
            onChange={(event) => state.select({ category: event.target.value })}
          >
            <option value="all">Все области</option>
            {Object.entries(categories).map(([id, label]) => (
              <option value={id} key={id}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
      {rows.length === 0 ? (
        <p>Нет результатов по выбранным фильтрам.</p>
      ) : (
        <div
          className="formal-table-scroll"
          role="region"
          aria-label="Полный журнал формальных проверок"
        >
          <table className="formal-table">
            <thead>
              <tr>
                <th>Проверка и основание</th>
                <th>Результат</th>
                <th>Предмет проверки</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id}>
                  <td data-label="Проверка и основание">
                    <Button variant="ghost" onClick={() => state.select({ check: row.id })}>
                      {displayText(row.title)}
                    </Button>
                    <p className="formal-muted">{categories[row.category]}</p>
                    <p>{displayText(row.basis)}</p>
                  </td>
                  <td data-label="Результат">
                    <CheckStatus outcome={row.outcome} stale={row.freshness === 'stale'} />
                  </td>
                  <td data-label="Предмет проверки">
                    <CheckSubjects subjects={row.subjects} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </details>
  );
}

function matchesOutcome(row: CheckRow, outcome: string): boolean {
  if (outcome === 'all') return true;
  return outcome === 'stale' ? row.freshness === 'stale' : row.outcome === outcome;
}
