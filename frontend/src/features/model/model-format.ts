export function kindName(kind: string): string {
  return (
    (
      {
        system: 'Система',
        component: 'Компонент',
        platform: 'Платформа',
        actor: 'Участник',
        data: 'Данные',
        interface: 'Интерфейс',
      } as Record<string, string>
    )[kind] ?? kind
  );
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
  const names: Readonly<Record<string, string>> = {
    purpose: 'Назначение',
    design_origin: 'Происхождение',
    constraints: 'Ограничения',
    unknowns: 'Открытые вопросы',
    exclusions: 'Исключения',
    responsibility: 'Ответственность',
    schedule: 'Расписание',
    role: 'Роль',
    description: 'Описание',
    composition: 'Состав данных',
    classification: 'Классификация',
    retention_period: 'Срок хранения',
    storage_description: 'Хранение',
    periodicity: 'Периодичность',
    readiness: 'Готовность данных',
    transfer_window: 'Окно передачи',
  };
  return names[name] ?? name.replaceAll('_', ' ');
}

export function qualityName(status: string): string {
  return (
    (
      {
        confirmed: 'Подтверждено',
        needs_review: 'Требует проверки',
        violation: 'Нарушение',
        insufficient_data: 'Недостаточно данных',
      } as Record<string, string>
    )[status] ?? status
  );
}

export function approvalName(status: string): string {
  return (
    (
      {
        not_requested: 'Не запрошено',
        pending: 'Ожидает решения',
        stale: 'Устарело',
        approved: 'Согласовано',
        rejected: 'Отклонено',
      } as Record<string, string>
    )[status] ?? status
  );
}
import { displayText } from '../../shared/ui/content/display-text';
import type { ModelView } from '../../shared/api/resources/diagrams';

export function isInteractionView(view: ModelView): boolean {
  return (
    view.projection.edges.some((edge) => edge.kind === 'interaction') &&
    !view.projection.edges.some((edge) => edge.kind === 'data_flow')
  );
}

export function accessName(mode: string): string {
  return (
    (
      {
        read: 'Чтение',
        write: 'Запись',
        read_write: 'Чтение и запись',
        not_applicable: 'Не применимо',
      } as Record<string, string>
    )[mode] ?? displayText(mode)
  );
}
