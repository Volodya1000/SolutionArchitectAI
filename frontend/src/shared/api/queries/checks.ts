import { useQuery } from '@tanstack/react-query';
import { useTaskScope } from '../scope/task-context';
import { readChecks, type Journal, type Report } from '../resources/checks';
import { taskKeys } from './query-keys';

export function useChecks(enabled = true) {
  const scope = useTaskScope();
  return useQuery({
    enabled,
    queryKey: taskKeys(scope.key).checks(),
    queryFn: () => readChecks(scope.taskId),
    staleTime: 0,
    retry: false,
  });
}
export function latestChecks(journal: Journal) {
  const seen = new Set<string>();
  const result: Report[] = [];
  for (const record of journal.history) {
    const { declaration: d, operation_id: id } = record.command;
    if (d.kind !== 'deadline' || !journal.current_ids.includes(id)) continue;
    const key = [d.requirement_id, d.source_id, d.flow_id].join('/');
    if (!seen.has(key)) result.push(record);
    seen.add(key);
  }
  return result;
}

export const labels = {
  passed: 'Срок соблюдён',
  violation: 'Нарушение срока',
  not_run: 'Не проверено',
  not_applicable: 'Неприменимо',
};

export function summary(journal: Journal) {
  if (!journal.version) return 'Нет черновика';
  if (!journal.draft) return 'Ошибка структуры';
  const checks = latestChecks(journal);
  const outcomes = checks.map((c) => c.outcome);
  if (!checks.length) return 'Сроки не проверены';
  if (outcomes.includes('violation')) return 'Нарушение срока';
  if (outcomes.includes('not_run')) return 'Недостаточно данных';
  return outcomes.includes('passed') ? 'Проверен только срок' : 'Условие неприменимо';
}

export function correction(report: Report) {
  const rule = report.command.declaration;
  if (rule.kind !== 'deadline') return '';
  return (
    'Укажи для потока «' +
    report.flow +
    '» срок готовности (сейчас ' +
    (report.actual ?? 'не задан') +
    ') не позднее ' +
    rule.limit +
    ' ' +
    rule.zone +
    ' того же дня. Сохрани старт, направление, данные и вызов. Объясни последствия. Основание — «' +
    report.source.quote +
    '».'
  );
}
