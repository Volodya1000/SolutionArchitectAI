import type { DiagramSource } from '../../shared/api/resources/diagrams';
import { revisionLabel } from '../../shared/ui/labels/revision-label';

export function checkOutcomeName(outcome: string): string {
  const names: Readonly<Record<string, string>> = {
    passed: 'Пройдено',
    violation: 'Нарушение',
    not_applicable: 'Не применимо',
    not_checked: 'Не проверено',
    not_run: 'Не проверено',
    manual_confirmed: 'Подтверждено человеком',
    human_confirmed: 'Подтверждено человеком',
    human_verified: 'Проверено человеком',
  };
  return names[outcome] ?? 'Результат недоступен';
}

export function checkOutcomeTone(outcome: string): string {
  if (outcome === 'passed' || outcome === 'human_confirmed' || outcome === 'human_verified')
    return 'success';
  if (outcome === 'violation') return 'danger';
  return outcome === 'not_applicable' ? 'neutral' : 'warning';
}

export function checkRunName(status: string): string {
  const names: Readonly<Record<string, string>> = {
    queued: 'Ожидает запуска',
    running: 'Выполняется',
    completed: 'Завершена',
    failed: 'Не завершена',
  };
  return names[status] ?? 'Состояние недоступно';
}

export function checkDate(value: string): string {
  return new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short' }).format(
    new Date(value),
  );
}

export function readableCheckRevision(source: DiagramSource, label?: string): string {
  if (source.kind === 'draft') return `Черновик №${source.version}`;
  return label
    ? revisionLabel(label, source.sha)
        .replace(/\b[a-f0-9]{12,64}\b/giu, '')
        .replace(/\s*·\s*$/u, '')
    : 'Опубликованная редакция';
}
