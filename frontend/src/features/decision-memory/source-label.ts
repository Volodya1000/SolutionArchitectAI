import type { MemorySource } from './decision-display';

export function sourceName(source: MemorySource): string {
  return source.alias || source.original_name || source.path || 'Источник';
}

export function sourceCaption(source: MemorySource, position: number): string {
  const locator = source.locator;
  if (!locator || locator.kind === 'lines')
    return (source.fragment_id ? 'Цитата ' : 'Документ ') + (position + 1);
  const names: Readonly<Record<string, string>> = {
    page: 'Страница',
    paragraph: 'Абзац',
    table_cell: 'Ячейка',
  };
  const range =
    locator.start === locator.end ? String(locator.start) : `${locator.start}–${locator.end}`;
  return `${names[locator.kind] ?? 'Фрагмент'} ${range}`;
}
