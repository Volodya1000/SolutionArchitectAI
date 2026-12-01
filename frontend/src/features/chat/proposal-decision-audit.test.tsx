import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { proposalFixture, proposalProgressFixture } from '../../shared/api/proposal-test-fixtures';
import { fixtureId } from '../../shared/api/test-network-fixtures';
import { sessionStore } from '../../shared/ui/session-storage';
import { ProposalCard } from './proposal-card';

const server = setupServer();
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

it.each(['rejected', 'accepted'] as const)(
  'shows the server reviewer and decision time for $0 without attributing the decision to the requester',
  async (status) => {
    const decidedAt = '2026-12-02T13:14:15Z';
    server.use(
      http.get('/api/tasks/:task/proposals/:proposal/status', () =>
        HttpResponse.json(proposalProgressFixture(status)),
      ),
      http.get('/api/tasks/:task/proposals/:proposal', () =>
        HttpResponse.json({
          ...proposalFixture,
          status,
          actions: [],
          reason: status === 'rejected' ? 'Не подходит стратегия' : null,
          accepted_version: status === 'accepted' ? 8 : null,
          accepted_digest: status === 'accepted' ? proposalFixture.candidate_digest : null,
          decision_actor_id: fixtureId('reviewer'),
          decision_actor_name: 'Мария Ревьюер',
          decided_at: decidedAt,
        }),
      ),
    );
    show();
    const decision = await screen.findByRole('region', { name: 'Решение архитектора' });
    expect(within(decision).getByText('Решение принял: Мария Ревьюер')).toBeVisible();
    const time = within(decision).getByLabelText('Время решения');
    expect(time).toHaveAttribute('datetime', decidedAt);
    expect(time).toBeVisible();
    expect(within(decision).queryByText(/Архитектор демо/)).not.toBeInTheDocument();
  },
);
