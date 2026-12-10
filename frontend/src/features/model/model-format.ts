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

export function formatValue(value: string | number | boolean | string[] | null): string {
  if (value === null) return 'Не задано';
  if (typeof value === 'boolean') return value ? 'Да' : 'Нет';
  return displayText(Array.isArray(value) ? value.join(', ') : String(value));
}

export function attributeName(name: string): string {
  const names: Readonly<Record<string, string>> = {
    responsibility: 'Ответственность',
    schedule: 'Расписание',
    role: 'Роль',
    description: 'Описание',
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
import { displayText } from '../../shared/ui/display-text';
