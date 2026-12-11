import { expect, it } from 'vitest';
import {
  displayText,
  displayTitle,
  distinctDisplayTexts,
  parseCodedRow,
  markdownCells,
  sameDisplayText,
  sourceLabel,
} from './display-text';

it('reads a factual coded row and prose that embeds the row without changing the saved input', () => {
  const raw = '| R-02 | Получать справочник до 06:15. |';
  expect(parseCodedRow(raw)).toEqual({ code: 'R-02', text: 'Получать справочник до 06:15.' });
  expect(displayText(raw)).toBe('R-02: Получать справочник до 06:15.');
  expect(displayText(raw, { omitCode: true })).toBe('Получать справочник до 06:15.');
  expect(displayText(`Основание: ${raw} Ежедневный процесс.`)).toBe(
    'Основание: R-02: Получать справочник до 06:15. Ежедневный процесс.',
  );
  expect(raw).toBe('| R-02 | Получать справочник до 06:15. |');
});

it.each([
  'A | B',
  '| R-02 | A | B |',
  'literal | R-02 | A | B | end',
  'x \\| y',
  '`| R-02 | value |`',
  '```text\n| R-02 | literal |\n```',
  '@startuml\n| R-02 | lane |\n@enduml',
])('preserves real pipes and code: %s', (raw) => {
  expect(displayText(raw)).toBe(raw);
});

it('deduplicates structural equivalents but retains genuinely different source and normalized meaning', () => {
  expect(sameDisplayText('| R-02 | Получить справочник. |', 'Получить справочник.')).toBe(true);
  expect(
    distinctDisplayTexts(['# Заголовок', 'Заголовок', 'Хранить 30 дней.', 'Хранить 60 дней.']),
  ).toEqual(['# Заголовок', 'Хранить 30 дней.', 'Хранить 60 дней.']);
  expect(sameDisplayText('Хранить минимум 30 дней.', 'Хранить 30 дней.')).toBe(false);
});

it('uses source identity and concise locator labels without reproducing a whole sentence as a heading', () => {
  expect(sourceLabel({ quote: '| N-01 | Не более пяти секунд. |' })).toBe('N-01');
  expect(
    sourceLabel({
      quote: 'Other statement',
      locator: { kind: 'lines', start: 3, end: 4, section: 'Very long repeated document heading' },
    }),
  ).toBe('Строки 3–4');
  expect(displayTitle('### Контекст\nТекст')).toBe('Контекст');
});

it('keeps the source code in a truncated title without leaking Markdown row delimiters', () => {
  expect(displayTitle('| R-02 | Получать справочник', 'Источник', Infinity)).toBe(
    'R-02 · Получать справочник',
  );
  expect(displayTitle('| R-02 | Справочник |')).toBe('R-02 · Справочник');
});

it('preserves multi-backtick code spans and real pipes as complete source-table cell values', () => {
  expect(markdownCells('| ``code ` with | pipe`` | X |')).toEqual(['``code ` with | pipe``', 'X']);
  expect(markdownCells('| Value | `A|B` |')).toEqual(['Value', '`A|B`']);
});

it('retains distinct coded identities even when both source statements match', () => {
  const left = '| R-02 | Shared obligation. |';
  const right = '| R-03 | Shared obligation. |';
  expect(sameDisplayText(left, right)).toBe(false);
  expect(distinctDisplayTexts(['Shared obligation.', left, right])).toEqual([left, right]);
});

it('does not collapse meaningful whitespace within genuine code', () => {
  expect(sameDisplayText('```py\nprint("a  b")\n```', '```py\nprint("a b")\n```')).toBe(false);
  expect(distinctDisplayTexts(['`a  b`', '`a b`'])).toEqual(['`a  b`', '`a b`']);
});

it('preserves nested fenced and multiline multi-backtick code byte for byte', () => {
  const nested = '````md\n```text\n| SEC-01 | literal code row |\n```\n````';
  const inline = '``line `\n| SEC-01 | literal |\n``';
  expect(displayText(nested)).toBe(nested);
  expect(displayText(inline)).toBe(inline);
});

it('does not merge multiline source excerpts with different explicit row identities', () => {
  const first = '| R-01 | Хранить 30 дней |\n| SEC-01 | Использовать TLS |';
  const other = '| R-02 | Хранить 30 дней |\n| SEC-02 | Использовать TLS |';
  expect(sameDisplayText(first, other)).toBe(false);
  expect(distinctDisplayTexts([first, other])).toEqual([first, other]);
});

it('resumes readable prose after a matching longer closing fence', () => {
  const code = '````md\n```text\n| SEC-01 | literal |\n```\n````';
  expect(displayText(`${code}\n| R-02 | Prose after code. |`)).toBe(
    `${code}\nR-02: Prose after code.`,
  );
});

it.each(['    | SEC-01 | literal |', '\t| SEC-01 | literal |', '    | --- | --- |'])(
  'preserves indented code and its whitespace: %s',
  (raw) => {
    expect(displayText(raw)).toBe(raw);
    expect(parseCodedRow(raw)).toBeNull();
  },
);

it('uses escape parity to distinguish literal pipes from real column delimiters', () => {
  const slash = String.fromCharCode(92);
  expect(markdownCells(`| A ${slash.repeat(2)}| B |`)).toEqual([`A ${slash}`, 'B']);
  expect(markdownCells(`| A ${slash.repeat(3)}| B |`)).toEqual([`A ${slash}| B`]);
});
