import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it } from 'vitest';
import type { ModelDiff } from '../../shared/api/generated/types.gen';
import { fixtureId } from '../../shared/api/resources/test-network-fixtures';
import { PublicationChanges } from './publication-overview';

it('показывает итог с удалениями до раскрытия подробностей и все категории после', async () => {
  const diff: ModelDiff = {
    from_sha: 'a'.repeat(40),
    to_sha: 'b'.repeat(64),
    files: [],
    entities: [
      { collection: 'objects', id: fixtureId('old'), change: 'deleted', fields: [] },
      { collection: 'objects', id: fixtureId('new'), change: 'added', fields: [] },
      { collection: 'checks', id: fixtureId('check'), change: 'added', fields: [] },
      { collection: 'sources', id: fixtureId('brd'), change: 'changed', fields: ['name'] },
      { collection: 'views', id: fixtureId('view'), change: 'deleted', fields: [] },
    ],
  };
  const user = userEvent.setup();
  render(<PublicationChanges diff={diff} />);
  const summary = screen.getByText(/По категориям · Добавлено 2 · Изменено 1 · Удалено 2/);
  expect(summary).toBeVisible();
  expect(screen.getByText('Объекты')).not.toBeVisible();
  await user.tab();
  expect(summary).toHaveFocus();
  await user.click(summary);
  const list = screen.getByRole('list', { name: 'Изменения по категориям' });
  expect(list).toBeVisible();
  const items = within(list).getAllByRole('listitem');
  expect(items).toHaveLength(4);
  expect(items[0]).toHaveTextContent('Добавлено 1 · Удалено 1');
  expect(items[3]).toHaveTextContent('Представления');
  await user.click(summary);
  expect(list).not.toBeVisible();
});
