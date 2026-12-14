import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it } from 'vitest';
import { OriginalText, ReadableContent } from './readable-content';

it('renders a real table safely, preserving literal pipe content in escaped cells', () => {
  render(<ReadableContent text={'| Имя | Значение |\n| --- | --- |\n| Символ | A \\| B |'} />);
  const table = screen.getByRole('table');
  expect(within(table).getByRole('cell', { name: 'A | B' })).toBeVisible();
  expect(screen.queryByText('| --- | --- |')).not.toBeInTheDocument();
});

it('shows a coded sentence once and preserves its exact raw source behind a deliberate original action', async () => {
  const raw = '| R-02 | Получать справочник до 06:15. |';
  render(
    <>
      <ReadableContent text={raw} />
      <OriginalText text={raw} />
    </>,
  );
  expect(screen.getByText('Получать справочник до 06:15.')).toBeVisible();
  expect(screen.queryByText(raw)).not.toBeInTheDocument();
  await userEvent.click(screen.getByText('Оригинал'));
  expect(screen.getByText(raw)).toBeVisible();
});

it('does not parse a genuine code block as a Markdown table or execute raw HTML', () => {
  const code = '```text\n| ID | Value |\n| --- | --- |\n| R-02 | X |\n```';
  render(
    <>
      <ReadableContent text={code} />
      <ReadableContent text={'<script>alert(1)</script>'} />
    </>,
  );
  expect(screen.queryByRole('table')).not.toBeInTheDocument();
  expect(screen.getByText(code, { normalizer: (text) => text })).toBeVisible();
  expect(screen.getByText('<script>alert(1)</script>')).toBeVisible();
});

it('keeps inline code and escaped pipes inside the actual table cell', () => {
  render(
    <ReadableContent
      text={'| Name | Value |\n| --- | --- |\n| Logical OR | `A|B` |\n| Escaped | C \\| D |'}
    />,
  );
  const table = screen.getByRole('table');
  expect(within(table).getByRole('cell', { name: '`A|B`' })).toBeVisible();
  expect(within(table).getByRole('cell', { name: 'C | D' })).toBeVisible();
});

it('renders all fields of an unheaded catalog record without table delimiters', () => {
  render(
    <ReadableContent text="| Система учёта | Готов полный справочник к 05:45 | HTTPS | 443 |" />,
  );
  expect(screen.getByText('Система учёта')).toBeVisible();
  expect(screen.getByText('Готов полный справочник к 05:45')).toBeVisible();
  expect(screen.getByText('HTTPS')).toBeVisible();
  expect(screen.getByText('443')).toBeVisible();
  expect(screen.queryByText(/\|/u)).not.toBeInTheDocument();
});

it.each(['    | SEC-01 | literal |', '\t| SEC-01 | literal |'])(
  'renders code-indented source as code, preserving every character: %s',
  (raw) => {
    render(<ReadableContent text={raw} />);
    expect(screen.getByText(raw, { normalizer: (text) => text, selector: 'pre' })).toBeVisible();
  },
);

it('reflows PDF columns in requirements but preserves literal indented source', () => {
  const text = 'F-12             Проверить дату\n                 перед загрузкой.';
  render(
    <>
      <ReadableContent text={text} pdfRequirement />
      <ReadableContent text={text} />
    </>,
  );
  expect(screen.getByText('F-12 Проверить дату перед загрузкой.', { selector: 'p' })).toBeVisible();
  expect(screen.getByText('перед загрузкой.', { selector: 'pre' })).toBeVisible();
});
