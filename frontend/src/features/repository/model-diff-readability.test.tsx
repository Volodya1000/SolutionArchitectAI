import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it } from 'vitest';
import { fixtureId } from '../../shared/api/test-network-fixtures';
import type { ModelDiff } from '../../shared/api/generated/types.gen';
import { RepositoryDiffSummary, RepositoryModelDiff } from './model-diff';

const check = fixtureId('structure-check');
const decision = fixtureId('accepted-decision');
const diff: ModelDiff = {
  from_sha: 'a'.repeat(40),
  to_sha: 'b'.repeat(40),
  entities: [
    { collection: 'checks', id: check, change: 'deleted', fields: [] },
    { collection: 'decisions', id: decision, change: 'added', fields: ['proposal'] },
  ],
  files: [
    {
      path: `checks/${check}.json`,
      change: 'deleted',
      before: '{"status":"confirmed"}',
      after: null,
    },
    {
      path: `decisions/${decision}.json`,
      change: 'added',
      before: null,
      after: '{"proposal":"Назначить отдельный загрузчик."}',
    },
  ],
};

it('summarizes check updates without using technical IDs as object names', () => {
  render(<RepositoryDiffSummary diff={diff} />);
  expect(screen.getByText('Решение')).toBeVisible();
  expect(screen.getByText('Обновлены результаты проверок (1).')).toBeVisible();
  expect(screen.queryByText(new RegExp(check))).not.toBeInTheDocument();
  expect(screen.queryByText(new RegExp(decision))).not.toBeInTheDocument();
});

it('keeps exact file paths and before/after values in the full comparison', async () => {
  render(<RepositoryModelDiff diff={diff} label="Сравнение редакций" />);
  await userEvent.click(screen.getByText('Полный diff файлов (2)'));
  await userEvent.click(screen.getByText(`Удалено · checks/${check}.json`));
  expect(screen.getByText('{"status":"confirmed"}')).toBeVisible();
  await userEvent.click(screen.getByText(`Добавлено · decisions/${decision}.json`));
  expect(screen.getByText('{"proposal":"Назначить отдельный загрузчик."}')).toBeVisible();
});
