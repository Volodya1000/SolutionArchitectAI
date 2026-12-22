import { useSearchParams } from 'react-router';
import { useExtractionHistory } from '../../../shared/api/queries/use-extraction-history';
import { AnalysisOption } from '../../../shared/ui/labels/analysis-option';
import { Button } from '../../../shared/ui/button';

function hasHistory(hasPrevious: boolean, count: number, selected: string, newHistory: boolean) {
  return Boolean(hasPrevious || count || selected || newHistory);
}
function selectedRun(search: URLSearchParams) {
  return search.get('historyRun') ?? search.get('run') ?? '';
}
export function HistorySelection({
  hasPrevious,
  disabled,
  newHistory,
  setNewHistory,
}: {
  hasPrevious: boolean;
  disabled: boolean;
  newHistory: boolean;
  setNewHistory: (value: boolean) => void;
}) {
  const [search, setSearch] = useSearchParams();
  const { runs, history } = useExtractionHistory();
  const selected = selectedRun(search);
  if (!hasHistory(hasPrevious, runs.length, selected, newHistory)) return null;
  return (
    <>
      <label className="checkbox-label">
        <input
          type="checkbox"
          disabled={disabled}
          checked={newHistory}
          onChange={(e) => setNewHistory(e.target.checked)}
        />
        Начать с новой историей уточнений
      </label>
      {!newHistory && (
        <>
          <p className="notice">
            Оставьте флажок снятым, чтобы использовать прежние ответы. Отметьте его для независимого
            анализа.
          </p>
          {(runs.length > 0 || selected) && (
            <label className="field-label">
              История уточнений
              <select
                value={selected}
                disabled={disabled}
                onChange={(event) => {
                  const next = new URLSearchParams(search);
                  next.set('historyRun', event.target.value);
                  void setSearch(next);
                }}
              >
                <option value="">Общая история задачи</option>
                {selected && !runs.some((run) => run.id === selected) && (
                  <option value={selected}>История выбранного анализа</option>
                )}
                {runs.map((run) => (
                  <AnalysisOption key={run.id} run={run} />
                ))}
              </select>
            </label>
          )}
        </>
      )}
      {!newHistory && history.hasNextPage && (
        <Button
          type="button"
          variant="ghost"
          disabled={history.isFetchingNextPage}
          onClick={() => {
            void history.fetchNextPage();
          }}
        >
          Загрузить ещё истории
        </Button>
      )}
    </>
  );
}
