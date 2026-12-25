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

export function measurementEnvironment(rule: Report['command']['declaration']) {
  return rule.kind === 'timeout' ? rule.measurement?.environment : undefined;
}

export function flowLabel(entry: Report) {
  return entry.command.declaration.kind === 'timeout' ? 'Поток данных · ' + entry.flow : entry.flow;
}

export function latestChecks(journal: Journal, kind: 'deadline' | 'timeout' = 'deadline') {
  const selected = new Map<string, Report>();
  const observed = new Set<string>();
  const current = new Set(journal.current_ids);
  for (const record of journal.history) {
    const { declaration: d, operation_id: id } = record.command;
    if (d.kind !== kind || !current.has(id)) continue;
    const binding = [d.requirement_id, d.source_id, d.flow_id].join('/');
    // Keep each environment independent. Plans matter only while the binding has no samples.
    const environment = measurementEnvironment(d);
    if (environment) {
      observed.add(binding);
      selected.delete(binding);
    } else if (observed.has(binding)) continue;
    const key = environment ? binding + '/' + environment : binding;
    if (!selected.has(key)) selected.set(key, record);
  }
  return [...selected.values()];
}

export const labels = {
  passed: 'Срок соблюдён',
  violation: 'Нарушение срока',
  not_run: 'Не проверено',
  not_applicable: 'Неприменимо',
};

const measurementScopes = {
  loopback: 'Учебный замер',
  integration: 'Замер на стенде',
  production: 'Замер в рабочей среде',
};

export function resultLabel(entry: Report) {
  const rule = entry.command.declaration;
  if (rule.kind !== 'timeout')
    return entry.outcome ? labels[entry.outcome] : 'Частично подтверждено человеком';
  if (!rule.measurement) return 'План замера · без результата';
  const scope = measurementScopes[rule.measurement.environment];
  if (entry.outcome === 'passed') return scope + ' · ответ в пределах лимита';
  if (entry.outcome === 'violation') return scope + ' · ответ не получен в срок';
  return scope + ' · недостаточно данных';
}

export function priorityCheck(journal: Journal) {
  const latest = [...latestChecks(journal), ...latestChecks(journal, 'timeout')];
  return latest.find((r) => r.outcome === 'violation') ?? latest[0];
}

function clockSummary(checks: Report[], withMeasurements: boolean) {
  const outcomes = checks.map((c) => c.outcome);
  if (outcomes.includes('violation')) return 'Нарушение срока';
  if (outcomes.includes('not_run')) return 'Недостаточно данных';
  if (!outcomes.includes('passed')) return 'Условие неприменимо';
  return withMeasurements ? 'Срок готовности соблюдён' : 'Проверен только срок';
}

export function summary(journal: Journal) {
  if (!journal.version) return 'Нет черновика';
  if (!journal.draft) return 'Ошибка структуры';
  const clocks = latestChecks(journal);
  const measurements = latestChecks(journal, 'timeout');
  const first = measurements.find((r) => r.outcome === 'violation') ?? measurements[0];
  if (!clocks.length) return first ? resultLabel(first) : 'Сроки не проверены';
  const clock = clockSummary(clocks, Boolean(first));
  return first ? clock + ' · ' + resultLabel(first) : clock;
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
