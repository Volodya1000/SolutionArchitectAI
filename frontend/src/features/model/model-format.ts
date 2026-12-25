import type { ModelView } from '../../shared/api/resources/diagrams';
import { displayText } from '../../shared/ui/content/display-text';

const kinds = new Map([
  ['system', 'Система'],
  ['component', 'Компонент'],
  ['platform', 'Платформа'],
  ['actor', 'Участник'],
  ['data', 'Данные'],
  ['interface', 'Интерфейс'],
]);

const attributes = new Map([
  ['purpose', 'Назначение'],
  ['design_origin', 'Происхождение'],
  ['constraints', 'Ограничения'],
  ['unknowns', 'Открытые вопросы'],
  ['exclusions', 'Исключения'],
  ['responsibility', 'Ответственность'],
  ['schedule', 'Расписание'],
  ['role', 'Роль'],
  ['description', 'Описание'],
  ['composition', 'Состав данных'],
  ['classification', 'Классификация'],
  ['retention_period', 'Срок хранения'],
  ['storage_description', 'Хранение'],
  ['periodicity', 'Периодичность'],
  ['readiness', 'Готовность данных'],
  ['transfer_window', 'Окно передачи'],
]);

const quality = new Map([
  ['confirmed', 'Подтверждено'],
  ['needs_review', 'Требует проверки'],
  ['violation', 'Нарушение'],
  ['insufficient_data', 'Недостаточно данных'],
]);

const approvals = new Map([
  ['not_requested', 'Не запрошено'],
  ['pending', 'Ожидает решения'],
  ['stale', 'Устарело'],
  ['approved', 'Согласовано'],
  ['rejected', 'Отклонено'],
]);

const access = new Map([
  ['read', 'Чтение'],
  ['write', 'Запись'],
  ['read_write', 'Чтение и запись'],
  ['not_applicable', 'Не применимо'],
]);

export function kindName(kind: string): string {
  return kinds.get(kind) ?? kind;
}

export function modelName(name: string): string {
  const readable = displayText(name);
  if (!readable.includes('_')) return readable;
  const words = readable.replaceAll('_', ' ');
  return words.charAt(0).toLocaleUpperCase('ru-RU') + words.slice(1);
}

export function formatValue(value: string | number | boolean | string[] | null): string {
  if (value === null) return 'Не задано';
  if (typeof value === 'boolean') return value ? 'Да' : 'Нет';
  return displayText(Array.isArray(value) ? value.join(', ') : String(value));
}

export function attributeName(name: string): string {
  return attributes.get(name) ?? name.replaceAll('_', ' ');
}

export function qualityName(status: string): string {
  return quality.get(status) ?? status;
}

export function approvalName(status: string): string {
  return approvals.get(status) ?? status;
}

export function isInteractionView(view: ModelView): boolean {
  return (
    view.projection.edges.some((edge) => edge.kind === 'interaction') &&
    !view.projection.edges.some((edge) => edge.kind === 'data_flow')
  );
}

export function accessName(mode: string): string {
  return access.get(mode) ?? displayText(mode);
}
