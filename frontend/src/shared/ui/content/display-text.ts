export type CodedRow = { code: string; text: string };
const codePattern = '[A-ZА-ЯЁ][A-ZА-ЯЁ0-9]{0,11}-[0-9]{1,5}';
const codedRowPattern = new RegExp(
  `^\\s*\\|\\s*(${codePattern})\\s*\\|\\s*([^|\\n]+?)\\s*\\|\\s*$`,
  'u',
);

export function parseCodedRow(text: string): CodedRow | null {
  if (/^(?: {4,}| {0,3}\t)/u.test(text)) return null;
  const match = codedRowPattern.exec(text);
  return match ? { code: match[1]!, text: match[2]!.trim() } : null;
}

function plainSegment(text: string, omitCode: boolean): string {
  return text
    .split('\n')
    .map((line) => {
      if (isMarkdownSeparator(line)) return '';
      const row = parseCodedRow(line);
      if (row) return omitCode ? row.text : `${row.code}: ${row.text}`;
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

export function displayText(text: string, options: { omitCode?: boolean } = {}): string {
  const segments = displaySegments(text);
  const readable = segments
    .map((segment) =>
      segment.code ? segment.text : plainSegment(segment.text, options.omitCode ?? false),
    )
    .join('');
  return segments.some((segment) => segment.code) ? readable : readable.trim();
}

export function sameDisplayText(left: string, right: string): boolean {
  const leftCodes = explicitSourceCodes(left);
  const rightCodes = explicitSourceCodes(right);
  if (leftCodes.length && rightCodes.length && leftCodes.join('\n') !== rightCodes.join('\n'))
    return false;
  const leftSegments = displaySegments(displayText(left, { omitCode: true }));
  const rightSegments = displaySegments(displayText(right, { omitCode: true }));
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

function explicitSourceCodes(text: string): string[] {
  return displaySegments(text).flatMap((segment) =>
    segment.code
      ? []
      : segment.text.split('\n').flatMap((line) => {
          const row = parseCodedRow(line);
          return row ? [row.code] : [];
        }),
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
    else if (explicitSourceCodes(value).length && !explicitSourceCodes(result[equivalent]!).length)
      result[equivalent] = value;
  }
  return result;
}

export function displayTitle(text: string, fallback = 'Источник', maxLength = 100): string {
  const partial = new RegExp(
    `^\\s*\\|\\s*(${codePattern})\\s*\\|\\s*([^|\\n]+?)\\s*\\|?\\s*$`,
    'u',
  ).exec(text);
  const cells = parseMarkdownRow(text);
  const readable = partial
    ? `${partial[1]} · ${partial[2]!.trim()}`
    : cells
      ? cells.join(' · ')
      : displayText(text);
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
  if (/^(?: {4,}| {0,3}\t)/u.test(text)) return null;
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
    if (character === '\\') {
      const escaped = pipeEscape(trimmed, index, Boolean(code));
      cell += escaped.text;
      index += escaped.width - 1;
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

export type DisplaySegment = { text: string; code: boolean; block?: boolean };

export function displaySegments(text: string): DisplaySegment[] {
  const segments: DisplaySegment[] = [];
  const markers = /^(?: {4,}| {0,3}\t)|@startuml|`+|~{3,}/gmu;
  let cursor = 0;
  let marker = markers.exec(text);
  while (marker) {
    const start = marker.index;
    const boundary = protectedBoundary(text, start, marker[0]);
    if (boundary) {
      segments.push({ text: text.slice(cursor, start), code: false });
      segments.push({ text: text.slice(start, boundary.end), code: true, block: boundary.block });
      cursor = boundary.end;
      markers.lastIndex = cursor;
    }
    marker = markers.exec(text);
  }
  segments.push({ text: text.slice(cursor), code: false });
  return segments;
}

function protectedBoundary(
  text: string,
  start: number,
  marker: string,
): { end: number; block: boolean } | null {
  if (/^[ \t]/u.test(marker)) return { end: indentedEnd(text, start), block: true };
  if (marker === '@startuml') {
    const close = text.indexOf('@enduml', start + marker.length);
    return { end: close < 0 ? text.length : close + '@enduml'.length, block: true };
  }
  const prefix = text.slice(text.lastIndexOf('\n', start - 1) + 1, start);
  if (marker.length >= 3 && /^ {0,3}$/u.test(prefix))
    return { end: fenceEnd(text, start, marker), block: true };
  return marker.startsWith('`') ? { end: inlineEnd(text, start, marker), block: false } : null;
}

function fenceEnd(text: string, start: number, marker: string): number {
  const newline = text.indexOf('\n', start);
  if (newline < 0) return text.length;
  const closing = new RegExp(`^ {0,3}${marker[0]}{${marker.length},}[^\\S\\n]*$`, 'mu').exec(
    text.slice(newline + 1),
  );
  return closing ? newline + 1 + closing.index + closing[0].length : text.length;
}

function inlineEnd(text: string, start: number, marker: string): number {
  let close = text.indexOf(marker, start + marker.length);
  while (close >= 0) {
    if (text[close - 1] !== '`' && text[close + marker.length] !== '`')
      return close + marker.length;
    close = text.indexOf(marker, close + marker.length);
  }
  return text.length;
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

export function isMarkdownSeparator(text: string): boolean {
  if (/^(?: {4,}| {0,3}\t)/u.test(text) || text.includes('\n') || !text.includes('|')) return false;
  const cells = markdownCells(text);
  return cells.length > 1 && cells.every((cell) => /^:?-{3,}:?$/u.test(cell));
}

function indentedEnd(text: string, start: number): number {
  let cursor = start;
  while (cursor < text.length) {
    const newline = text.indexOf('\n', cursor);
    const end = newline < 0 ? text.length : newline;
    const line = text.slice(cursor, end);
    if (line.trim() && !/^(?: {4,}| {0,3}\t)/u.test(line)) return cursor;
    cursor = newline < 0 ? text.length : newline + 1;
  }
  return text.length;
}

function pipeEscape(text: string, start: number, code: boolean): { text: string; width: number } {
  const run = text.slice(start).match(/^\\+/u)![0].length;
  if (code || text[start + run] !== '|') return { text: '\\'.repeat(run), width: run };
  const escapedPipe = run % 2 === 1;
  return {
    text: '\\'.repeat(Math.floor(run / 2)) + (escapedPipe ? '|' : ''),
    width: run + (escapedPipe ? 1 : 0),
  };
}
