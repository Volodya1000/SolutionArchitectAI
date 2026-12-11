import { expect, it } from 'vitest';
import { locatorText } from './documents';

it.each([
  { page: 1, path: 'page/1/line/34', label: 'Страница 1 · строка 34' },
  { page: 3, path: 'page/3/line/24', label: 'Страница 3 · строка 24' },
  { page: 2, path: 'page/1/line/34', label: 'Страница 2' },
  { page: 1, path: 'unknown-parser-path', label: 'Страница 1' },
])('formats a saved PDF locator $path without inventing its line', ({ page, path, label }) => {
  expect(locatorText({ kind: 'page', start: page, end: page, section: '', path })).toBe(label);
});
