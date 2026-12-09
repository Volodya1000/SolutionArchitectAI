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
  return Array.isArray(value) ? value.join(', ') : String(value);
}
