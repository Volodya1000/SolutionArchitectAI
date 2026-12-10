import type { MemorySource } from './decision-display';

export function sourceName(source: MemorySource): string {
  return source.alias || source.original_name || source.path || 'Источник';
}

export function sourceLocation(source: MemorySource): string {
  const locator = source.locator;
  if (!locator) return source.section || 'Сохранённый фрагмент';
  const names: Readonly<Record<string, string>> = {
    lines: 'Строка',
    page: 'Страница',
    paragraph: 'Абзац',
    table_cell: 'Ячейка',
  };
  const range =
    locator.start === locator.end ? String(locator.start) : `${locator.start}–${locator.end}`;
  return `${names[locator.kind] ?? 'Фрагмент'} ${range}`;
}
