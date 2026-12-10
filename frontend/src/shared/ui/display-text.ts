export type CodedRow = { code: string; text: string };
const protectedText =
  /(```[\s\S]*?(?:```|$)|~~~[\s\S]*?(?:~~~|$)|`[^`]+`|@startuml[\s\S]*?(?:@enduml|$))/gu;
const codePattern = '[A-ZА-ЯЁ][A-ZА-ЯЁ0-9]{0,11}-[0-9]{1,5}';
const codedRowPattern = new RegExp(
  `^\\s*\\|\\s*(${codePattern})\\s*\\|\\s*([^|\\n]+?)\\s*\\|\\s*$`,
  'u',
);

export function parseCodedRow(text: string): CodedRow | null {
  const match = codedRowPattern.exec(text);
  return match ? { code: match[1]!, text: match[2]!.trim() } : null;
}

function plainSegment(text: string): string {
  return text
    .split('\n')
    .map((line) => {
      const row = parseCodedRow(line);
      if (row) return row.text;
      const inlineRow = new RegExp(
        `^([^|]*?)\\|\\s*(${codePattern})\\s*\\|\\s*([^|\\n]+?)\\s*\\|([^|]*)$`,
        'u',
      );
      return line
        .replace(
          inlineRow,
          (_match: string, before: string, code: string, body: string, after: string) =>
            `${before}${code}: ${body.trim()}${after}`,
        )
        .replace(/^\s{0,3}#{1,6}\s+/u, '');
    })
    .join('\n');
}

export function displayText(text: string): string {
  // Code and PlantUML are intentionally outside prose transformations.
  return displaySegments(text)
    .map((segment) => (segment.code ? segment.text : plainSegment(segment.text)))
    .join('')
    .trim();
}

export function sameDisplayText(left: string, right: string): boolean {
  const leftCode = parseCodedRow(left)?.code;
  const rightCode = parseCodedRow(right)?.code;
  if (leftCode && rightCode && leftCode !== rightCode) return false;
  const leftSegments = displaySegments(displayText(left));
  const rightSegments = displaySegments(displayText(right));
  return (
    leftSegments.length === rightSegments.length &&
    leftSegments.every((segment, index) => {
      const other = rightSegments[index]!;
      return (
        segment.code === other.code &&
        (segment.code
          ? segment.text === other.text
          : normalizedProse(segment.text) === normalizedProse(other.text))
      );
    })
  );
}

function normalizedProse(text: string): string {
  return text.replace(/\s+/gu, ' ').trim();
}

export function distinctDisplayTexts(values: readonly string[]): string[] {
  const result: string[] = [];
  for (const value of values) {
    if (!value.trim()) continue;
    const equivalent = result.findIndex((previous) => sameDisplayText(previous, value));
    if (equivalent < 0) result.push(value);
    else if (parseCodedRow(value) && !parseCodedRow(result[equivalent]!))
      result[equivalent] = value;
  }
  return result;
}

export function displayTitle(text: string, fallback = 'Источник', maxLength = 100): string {
  const partial = new RegExp(
    `^\\s*\\|\\s*(${codePattern})\\s*\\|\\s*([^|\\n]+?)\\s*\\|?\\s*$`,
    'u',
  ).exec(text);
  const readable = partial ? `${partial[1]} · ${partial[2]!.trim()}` : displayText(text);
  const clean =
    readable
      .split('\n')
      .find((line) => line.trim())
      ?.trim() ?? '';
  return clean.length > maxLength
    ? `${clean.slice(0, Math.max(0, maxLength - 1)).trimEnd()}…`
    : clean || fallback;
}

export function parseMarkdownRow(text: string): string[] | null {
  const line = text.trim();
  if (!line.startsWith('|') || !line.endsWith('|') || line.includes('\n') || line.includes('```'))
    return null;
  const cells = markdownCells(line);
  return cells.length > 1 && cells.some((cell) => cell && !/^:?-+:?$/u.test(cell)) ? cells : null;
}

export function markdownCells(line: string): string[] {
  const trimmed = line.trim();
  const cells: string[] = [];
  let cell = '';
  let code = 0;
  for (let index = 0; index < trimmed.length; index++) {
    const character = trimmed[index]!;
    if (character === '\\' && trimmed[index + 1] === '|') {
      cell += code ? '\\|' : '|';
      index++;
    } else if (character === '`') {
      const run = trimmed.slice(index).match(/^`+/u)![0].length;
      code = nextCodeDelimiter(code, run);
      cell += '`'.repeat(run);
      index += run - 1;
    } else if (character === '|' && !code) {
      cells.push(cell.trim());
      cell = '';
    } else cell += character;
  }
  cells.push(cell.trim());
  return stripOuterCells(cells, trimmed);
}

export function displaySegments(text: string): { text: string; code: boolean }[] {
  return text
    .split(protectedText)
    .map((segment, index) => ({ text: segment, code: index % 2 === 1 }));
}

export function sourceLabel(source: {
  quote: string;
  locator?: { kind: string; start: number; end: number; section?: string | null } | null;
}): string {
  const row = parseCodedRow(source.quote);
  if (row) return row.code;
  const locator = source.locator;
  if (!locator) return 'Источник';
  const kinds: Readonly<Record<string, string>> = {
    lines: locator.start === locator.end ? 'Строка' : 'Строки',
    page: 'Страница',
    paragraph: 'Абзац',
    table_cell: 'Ячейка',
  };
  return `${kinds[locator.kind] ?? 'Фрагмент'} ${locator.start}${locator.end !== locator.start ? `–${locator.end}` : ''}`;
}

function stripOuterCells(cells: string[], line: string): string[] {
  if (line.startsWith('|')) cells.shift();
  if (cells.at(-1) === '' && line.endsWith('|')) cells.pop();
  return cells;
}

function nextCodeDelimiter(current: number, run: number): number {
  if (current === 0) return run;
  return current === run ? 0 : current;
}
