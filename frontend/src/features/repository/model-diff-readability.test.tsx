import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it } from 'vitest';
import { fixtureId } from '../../shared/api/resources/test-network-fixtures';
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
  expect(screen.getByText(decision)).not.toBeVisible();
  await userEvent.click(screen.getAllByText('Технические поля объекта')[0]!);
  expect(screen.getByText(decision)).toBeVisible();
  const list = screen.getByRole('navigation', { name: 'Изменённые файлы' });
  expect(within(list).queryByText(/\.json$/u)).not.toBeInTheDocument();
  const search = screen.getByRole('searchbox', { name: /Найти изменение/ });
  await userEvent.type(search, 'проверка');
  expect(within(list).getAllByRole('button')).toHaveLength(1);
  await userEvent.click(within(list).getByRole('button', { name: /Проверка/ }));
  expect(
    within(screen.getByRole('article')).queryByText('Назначить отдельный загрузчик.'),
  ).not.toBeInTheDocument();
  await userEvent.click(screen.getByText('Файл целиком'));
  expect(screen.getByText('checks/' + check + '.json')).toBeVisible();
  expect(screen.getByText('{"status":"confirmed"}')).toBeVisible();
  await userEvent.clear(search);
  await userEvent.click(within(list).getByRole('button', { name: /Решение/ }));
  expect(screen.queryByText('{"status":"confirmed"}')).not.toBeInTheDocument();
  await userEvent.click(screen.getByText('Файл целиком'));
  expect(screen.getByText('decisions/' + decision + '.json')).toBeVisible();
  expect(screen.getByText('{"proposal":"Назначить отдельный загрузчик."}')).toBeVisible();
});

it('keeps reference identifiers collapsed while showing named endpoints, access and domain properties', async () => {
  const relation = fixtureId('flow-diff');
  const oldSource = fixtureId('old-source');
  const newTarget = fixtureId('new-target');
  const data = fixtureId('flow-data');
  const before = {
    id: relation,
    name: 'Получение справочника',
    source_id: oldSource,
    target_id: oldSource,
    semantics: { data_ids: [data], access_mode: 'read' },
    attributes: [{ name: 'schedule', value: '06:00 UTC' }],
  };
  const after = {
    ...before,
    target_id: newTarget,
    semantics: { data_ids: [data], access_mode: 'read_write' },
    attributes: [{ name: 'schedule', value: '06:05 UTC' }],
  };
  const referenceDiff: ModelDiff = {
    ...diff,
    entities: [
      {
        collection: 'relationships',
        id: relation,
        change: 'changed',
        fields: ['source_id', 'target_id', 'semantics', 'attributes'],
      },
    ],
    files: [
      {
        path: `relationships/${relation}.json`,
        change: 'changed',
        before: JSON.stringify(before),
        after: JSON.stringify(after),
      },
      {
        path: `objects/${newTarget}.json`,
        change: 'added',
        before: null,
        after: JSON.stringify({ id: newTarget, name: 'Новый загрузчик' }),
      },
    ],
  };
  render(<RepositoryModelDiff diff={referenceDiff} label="Изменение потока" />);
  expect(screen.getByText('Связь · Получение справочника')).toBeVisible();
  expect(screen.getByText('Куда: Связанный объект → Новый загрузчик')).toBeVisible();
  expect(screen.getByText('Чтение')).toBeVisible();
  expect(screen.getByText('Чтение и запись')).toBeVisible();
  expect(screen.getByText('Расписание: 06:05 UTC')).toBeVisible();
  for (const element of screen.getAllByText(oldSource)) expect(element).not.toBeVisible();
  await userEvent.click(screen.getByText('Технические поля объекта'));
  expect(screen.getAllByText(oldSource)[0]).toBeVisible();
});
it('names repository files and keeps raw metadata behind an explicit action', async () => {
  const model = {
    path: 'model.json',
    before: null,
    after: '{"workspace_id":"old-internal-name"}',
    change: 'added' as const,
  };
  render(
    <RepositoryModelDiff diff={{ ...diff, files: [...diff.files, model] }} label="Черновик" />,
  );
  expect(screen.queryByText('Отсутствует')).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: /model\.json/ }));
  expect(screen.getByText(model.after)).not.toBeVisible();
  await userEvent.click(screen.getByText('Файл целиком'));
  expect(screen.getByText(model.after)).toBeVisible();
});
