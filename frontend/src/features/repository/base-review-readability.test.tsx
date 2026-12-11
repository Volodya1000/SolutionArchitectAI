import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, expect, it, vi } from 'vitest';
import type { RepositoryHistory } from '../../shared/api/resources/repository';
import { fixtureId } from '../../shared/api/resources/test-network-fixtures';
import { TaskContext, createTaskScope } from '../../shared/api/scope/task-context';
import { DraftBaseReview } from './base-review';

const task = fixtureId('base-review-readability');
const head = 'b'.repeat(40);
const oldBase = 'a'.repeat(40);
const digest = 'c'.repeat(64);
const history: RepositoryHistory = {
  status: {
    binding: {
      task_id: task,
      project_id: fixtureId('project'),
      workspace_id: fixtureId('workspace'),
      repository_id: fixtureId('repository'),
      branch_ref: `refs/heads/task/${task}`,
      base_main_sha: oldBase,
      head_sha: head,
      git_state: 'ready',
    },
    observed_head: head,
    published_head: head,
    published_draft_version: 1,
    draft_version: 2,
    draft_base: oldBase,
    pending_operations: [],
  },
  observed_main_head: oldBase,
  drafts: [],
  publications: [],
};
const server = setupServer(
  http.get('/api/tasks/:task/architecture-draft/base-review', () =>
    HttpResponse.json({
      task_id: task,
      draft_version: 2,
      old_base: oldBase,
      new_head: head,
      draft_digest: digest,
      head_model_digest: digest,
      diff: { from_sha: head, to_sha: digest, entities: [], files: [] },
      reviewed_diff_digest: digest,
    }),
  ),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

it.each([
  { publishedHead: head, label: 'Опубликованная редакция №1' },
  { publishedHead: oldBase, label: 'Редакция рабочей ветки' },
])(
  'names the reviewed base as $label without exposing its SHA',
  async ({ publishedHead, label }) => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <TaskContext.Provider value={createTaskScope(task)}>
          <DraftBaseReview
            history={{ ...history, status: { ...history.status, published_head: publishedHead } }}
            onAccepted={vi.fn()}
          />
        </TaskContext.Provider>
      </QueryClientProvider>,
    );
    const user = userEvent.setup();
    await user.click(
      screen.getByRole('button', { name: 'Рассмотреть новое основание черновика №2' }),
    );
    const base = screen.getByRole('region', { name: 'Новое основание текущего черновика' });
    expect(await within(base).findByText(label)).toBeVisible();
    expect(within(base).getByText(head, { exact: true })).not.toBeVisible();
    await user.click(within(base).getByText('Технические сведения основания', { exact: true }));
    expect(within(base).getByText(head, { exact: true })).toBeVisible();
    expect(within(base).getByText(oldBase, { exact: true })).toBeVisible();
    expect(within(base).getByText(digest, { exact: true })).toBeVisible();
    expect(within(base).getByRole('button', { name: 'Принять новое основание' })).toBeDisabled();
  },
);
