import { expect, it } from 'vitest';
import { questionSummary } from './question-summary';

it('retains the full choice and its scope in a short preview', () => {
  expect(
    questionSummary(
      'Необходимо согласовать срок для заявок до 1 мая (R-04). Допустимо ли проектирование без этих параметров?',
    ),
  ).toBe('Уточните срок для заявок до 1 мая.');
  const distinct = 'Нужно ли хранить данные 15 дней? С какого момента?';
  expect(questionSummary(distinct)).toBe(distinct);
});
