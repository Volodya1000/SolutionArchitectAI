import { checkDate, checkRunName, readableCheckRevision } from './check-format';
import type { useFormalChecks } from './check-state';

type State = ReturnType<typeof useFormalChecks>;

export function CheckSnapshotPicker({ state }: { state: State }) {
  const choices = state.sources.data ?? [];
  if (choices.length === 0) return null;
  const pinned =
    state.source &&
    !choices.some((item) => JSON.stringify(item.source) === JSON.stringify(state.source));
  return (
    <label className="formal-snapshot">
      Редакция проверки
      <select
        value={state.source ? JSON.stringify(state.source) : ''}
        onChange={(event) =>
          state.select({
            snapshot: event.target.value,
            checkRun: undefined,
            check: undefined,
            coverage: undefined,
            riskVerification: undefined,
          })
        }
      >
        {pinned && <option value={JSON.stringify(state.source)}>Закреплённая редакция</option>}
        {choices.map((item) => (
          <option key={JSON.stringify(item.source)} value={JSON.stringify(item.source)}>
            {readableCheckRevision(item.source, item.label)}
          </option>
        ))}
      </select>
    </label>
  );
}

export function CheckHistoryPicker({ state }: { state: State }) {
  const runs = state.runs.data ?? [];
  if (runs.length === 0) return null;
  return (
    <label className="formal-history">
      История запусков
      <select
        value={state.runId ?? ''}
        onChange={(event) => {
          const selected = runs.find((item) => item.id === event.target.value);
          state.select({
            ...(selected ? { snapshot: JSON.stringify(selected.source) } : {}),
            checkRun: selected?.id,
            check: undefined,
            coverage: undefined,
            riskVerification: undefined,
          });
        }}
      >
        <option value="">Последние результаты выбранной редакции</option>
        {runs.map((run, index) => (
          <option key={run.id} value={run.id}>
            Проверка №{runs.length - index} · {readableCheckRevision(run.source)} ·{' '}
            {checkDate(run.created_at)} · {checkRunName(run.status)}
          </option>
        ))}
      </select>
    </label>
  );
}
