import { createElement, type ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, type RenderResult, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll } from 'vitest';
import {
  proposalChoicesFixture,
  proposalFixture,
  proposalProgressFixture,
  proposalReceiptFixture,
} from '../../../../shared/api/resources/proposal-test-fixtures';
import { fixtureId } from '../../../../shared/api/resources/test-network-fixtures';
import { sessionStore } from '../../../../shared/storage/session-storage';

export function setupProposalTests(): ReturnType<typeof setupServer> {
  const server = setupServer(
    http.get('/api/tasks/:task/chats/:chat/proposal-choices', () =>
      HttpResponse.json(proposalChoicesFixture),
    ),
    http.post('/api/tasks/:task/chats/:chat/proposals', () =>
      HttpResponse.json(proposalReceiptFixture({ status: 'running' })),
    ),
    http.get('/api/tasks/:task/proposals/:proposal', () => HttpResponse.json(proposalFixture)),
    http.get('/api/tasks/:task/proposals/:proposal/status', () =>
      HttpResponse.json(proposalProgressFixture()),
    ),
  );
  beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
  afterEach(() => {
    server.resetHandlers();
    sessionStore.clear();
  });
  afterAll(() => server.close());
  return server;
}

export function show(content: ReactNode): RenderResult & { client: QueryClient } {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return {
    client,
    ...render(createElement(QueryClientProvider, { client }, content)),
  };
}

export async function chooseEvidence(): Promise<void> {
  await userEvent.selectOptions(
    await screen.findByRole('combobox', { name: 'Требование' }),
    fixtureId('requirement'),
  );
  await userEvent.selectOptions(
    screen.getByRole('combobox', { name: 'Логический вид' }),
    fixtureId('view'),
  );
}
