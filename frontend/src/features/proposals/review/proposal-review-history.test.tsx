import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import {
  proposalFixture,
  proposalProgressFixture,
} from '../../../shared/api/resources/proposal-test-fixtures';
import { fixtureHash, fixtureId } from '../../../shared/api/resources/test-network-fixtures';
import { sessionStore } from '../../../shared/storage/session-storage';
import { ProposalCard } from './proposal-card';

const server = setupServer(
  http.get('/api/tasks/:task/proposals/:proposal/status', () =>
    HttpResponse.json(proposalProgressFixture('stale')),
  ),
  http.get('/api/tasks/:task/architecture', () =>
    HttpResponse.json({
      binding: {
        task_id: fixtureId('task'),
        project_id: fixtureId('project'),
        workspace_id: fixtureId('workspace'),
        repository_id: fixtureId('repository'),
        branch_ref: `refs/heads/task/${fixtureId('task')}`,
        base_main_sha: 'a'.repeat(40),
        head_sha: 'a'.repeat(40),
        git_state: 'ready',
      },
      observed_head: 'a'.repeat(40),
      published_draft_version: 7,
      published_head: 'a'.repeat(40),
      draft_version: 8,
      draft_base: 'a'.repeat(40),
      pending_operations: [],
    }),
  ),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterEach(() => {
  server.resetHandlers();
  sessionStore.clear();
});
afterAll(() => server.close());

function show() {
  return render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
        })
      }
    >
      <ProposalCard taskId={fixtureId('task')} messageId={proposalFixture.proposal_id} />
    </QueryClientProvider>,
  );
}

it('keeps the historical proposal diff separate from changes to the current base', async () => {
  server.use(
    http.get('/api/tasks/:task/proposals/:proposal', () =>
      HttpResponse.json({
        ...proposalFixture,
        status: 'stale',
        actions: ['revise'],
        stale_base: {
          version: 9,
          digest: fixtureHash('current-base'),
          observed_head: 'e'.repeat(40),
          diff: [
            {
              path: 'Вид / nodes',
              before: 'Сервис запросов',
              after: 'Сервис запросов\nНезависимый обработчик',
            },
          ],
          diagnostic: null,
        },
      }),
    ),
  );
  show();
  const comparison = await screen.findByRole('region', {
    name: 'Что изменилось с момента предложения',
  });
  expect(within(comparison).getByText('Текущая база: черновик №9')).toBeVisible();
  await userEvent.click(within(comparison).getByText('Изменения базы (1)'));
  expect(within(comparison).getByText('Сервис запросов Независимый обработчик')).toBeVisible();
  expect(within(comparison).queryByText('Загрузчик отвечает за R-01.')).not.toBeInTheDocument();
  const original = screen.getByRole('region', { name: 'Предложенные изменения' });
  await userEvent.click(within(original).getByText('Изменения модели (2)'));
  expect(within(original).getByText('Загрузчик отвечает за R-01.')).toBeVisible();
  expect(
    within(original).queryByText('Сервис запросов Независимый обработчик'),
  ).not.toBeInTheDocument();
  await userEvent.click(within(comparison).getByText('Технические сведения текущей базы'));
  expect(
    within(comparison).getByText(`Digest текущей базы: ${fixtureHash('current-base')}`),
  ).toBeVisible();
  expect(within(comparison).getByText(`Текущий Git HEAD: ${'e'.repeat(40)}`)).toBeVisible();
  expect(screen.getByRole('link', { name: 'BRD § 2' })).toHaveAttribute(
    'href',
    `/api/tasks/${fixtureId('task')}/architecture-draft/revisions/7/sources/${fixtureId('source')}/parsed`,
  );
});

it('shows a safe comparison blocker without reusing the original proposal changes', async () => {
  server.use(
    http.get('/api/tasks/:task/proposals/:proposal', () =>
      HttpResponse.json({
        ...proposalFixture,
        status: 'stale',
        actions: [],
        stale_base: {
          version: 10,
          digest: fixtureHash('unavailable-base'),
          observed_head: null,
          diff: [],
          diagnostic: 'proposal_comparison_source_unavailable',
        },
      }),
    ),
  );
  show();
  const comparison = await screen.findByRole('region', {
    name: 'Что изменилось с момента предложения',
  });
  expect(within(comparison).getByRole('alert')).toHaveTextContent(
    'Источник текущей базы недоступен или не прошёл проверку. Сравнение недоступно.',
  );
  expect(within(comparison).queryByText('Изменения базы (0)')).not.toBeInTheDocument();
  expect(within(comparison).queryByText('Загрузчик отвечает за R-01.')).not.toBeInTheDocument();
  expect(
    within(comparison).queryByText('Содержимое модели не изменилось.'),
  ).not.toBeInTheDocument();
  await userEvent.click(within(comparison).getByText('Технические сведения текущей базы'));
  expect(within(comparison).getByText('Текущий Git HEAD: недоступен')).toBeVisible();
});

it('distinguishes a head-only change from an unavailable model comparison', async () => {
  server.use(
    http.get('/api/tasks/:task/proposals/:proposal', () =>
      HttpResponse.json({
        ...proposalFixture,
        status: 'stale',
        actions: ['revise'],
        stale_base: {
          version: 7,
          digest: proposalFixture.base_digest,
          observed_head: 'f'.repeat(40),
          diff: [],
          diagnostic: null,
        },
      }),
    ),
  );
  show();
  const comparison = await screen.findByRole('region', {
    name: 'Что изменилось с момента предложения',
  });
  expect(within(comparison).getByText('Содержимое модели не изменилось.')).toBeVisible();
  expect(within(comparison).queryByRole('alert')).not.toBeInTheDocument();
  await userEvent.click(within(comparison).getByText('Технические сведения текущей базы'));
  expect(within(comparison).getByText(`Текущий Git HEAD: ${'f'.repeat(40)}`)).toBeVisible();
});
