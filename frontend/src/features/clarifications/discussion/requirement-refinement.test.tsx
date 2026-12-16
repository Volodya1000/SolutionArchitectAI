import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { fixtureId } from '../../../shared/api/resources/test-network-fixtures';
import type {
  RefinementCommand,
  RefinementEvent,
  RefinementReview,
} from '../../../shared/api/resources/requirement-refinements';
import { refinementCommandSchema } from '../../../shared/api/resources/requirement-refinements';
import { sessionStore } from '../../../shared/storage/session-storage';
import { RequirementRefinementReview } from './requirement-refinement';

const basis: RefinementReview['basis'] = {
  analysis: {
    run_id: fixtureId('run'),
    history_id: fixtureId('history'),
    cycle: 0,
    initialized: true,
    resume_pending: false,
    resume_version: 0,
    metadata: null,
    questions: [],
    decisions: [],
    risks: [],
    requirements: [],
    completed_cycles: [],
    conflict_assessments: [],
  },
  requirement_id: fixtureId('requirement'),
  previous_id: null,
  previous_text: 'Original retention rule',
  sources: [],
  sources_current: true,
};
const proposal: RefinementEvent = {
  operation_id: fixtureId('prepare'),
  author_id: fixtureId('author'),
  author: 'Архитектор',
  created_at: '2026-12-16T00:00:00Z',
  version: 1,
  proposal_id: fixtureId('proposal'),
  status: 'proposed',
  origin: 'model',
  model_name: 'test',
  basis,
  message_ids: [fixtureId('reply')],
  content: {
    text: 'Pilot retention rule',
    reason: 'Pilot capacity',
    scope: 'Pilot only',
    conditions: 'Unchanged schedule',
    divergence: 'Retention changes',
    open_remainder: 'Backups undecided',
  },
  reason: null,
  receipt: null,
};
let state: RefinementReview;
const commands: RefinementCommand[] = [];
const endpoint = `/api/chats/${fixtureId('chat')}/requirement-refinement`;
const server = setupServer(
  http.get(endpoint, () => HttpResponse.json(state)),
  http.post(endpoint, async ({ request }) => {
    commands.push(refinementCommandSchema.parse(await request.json()));
    return HttpResponse.json({ code: 'refinement_review_changed' }, { status: 409 });
  }),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterAll(() => server.close());
afterEach(() => {
  server.resetHandlers();
  commands.length = 0;
  sessionStore.clear();
});
function show(current = true) {
  state = {
    version: 1,
    current,
    basis,
    events: [proposal],
    history: [proposal],
    last_message_id: fixtureId('reply'),
  };
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <RequirementRefinementReview chatId={fixtureId('chat')} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
it('shows original and exact proposed wording, scope, divergence and unresolved work', async () => {
  show();
  expect(
    within(
      await screen.findByRole('article', { name: 'Предложение редакции требования' }),
    ).getByText('Pilot retention rule'),
  ).toBeVisible();
  expect(screen.getByText('До: Original retention rule')).toBeVisible();
  expect(screen.getByText('Backups undecided')).toBeVisible();
  expect(screen.getByText('Retention changes')).toBeVisible();
  expect(screen.getByRole('button', { name: 'Согласовать редакцию требования' })).toBeEnabled();
  expect(screen.queryByRole('button', { name: 'Сохранить дополнение' })).not.toBeInTheDocument();
});
it('sends only proposal identity for the first confirmation', async () => {
  show();
  await userEvent.click(
    await screen.findByRole('button', { name: 'Согласовать редакцию требования' }),
  );
  await screen.findByRole('alert');
  expect(commands).toHaveLength(1);
  expect(commands[0]).toMatchObject({
    action: 'accept',
    expected_version: 1,
    proposal_id: proposal.proposal_id,
  });
  expect(commands[0]?.operation_id).toMatch(/^[a-f0-9-]{36}$/);
});
it('prevents acceptance of stale bases while keeping the proposal readable', async () => {
  show(false);
  expect(
    await screen.findByRole('button', { name: 'Согласовать редакцию требования' }),
  ).toBeDisabled();
  expect(
    within(screen.getByRole('article', { name: 'Предложение редакции требования' })).getByText(
      'Pilot retention rule',
    ),
  ).toBeVisible();
  expect(screen.getByText(/Основание или обсуждение изменилось/)).toBeVisible();
});
it('requires a rejection reason and does not send an approval', async () => {
  show();
  const reject = await screen.findByRole('button', { name: 'Отказаться с причиной' });
  expect(reject).toBeDisabled();
  await userEvent.type(screen.getByLabelText('Причина отказа'), 'Uncovered exception');
  await userEvent.click(reject);
  await screen.findByRole('alert');
  expect(commands[0]).toMatchObject({
    action: 'reject',
    reason: 'Uncovered exception',
    proposal_id: proposal.proposal_id,
  });
});
it('edits a separate proposal before it can be approved', async () => {
  show();
  await userEvent.click(await screen.findByRole('button', { name: 'Уточнить предложение' }));
  await userEvent.clear(screen.getByLabelText('Предлагаемая формулировка со всеми условиями'));
  await userEvent.type(
    screen.getByLabelText('Предлагаемая формулировка со всеми условиями'),
    'Corrected pilot wording',
  );
  expect(
    screen.queryByRole('button', { name: 'Согласовать редакцию требования' }),
  ).not.toBeInTheDocument();
  await userEvent.click(
    screen.getByRole('button', { name: 'Сохранить новый вариант для рассмотрения' }),
  );
  await screen.findByRole('alert');
  expect(commands[0]).toMatchObject({
    action: 'refine',
    content: { ...proposal.content, text: 'Corrected pilot wording' },
  });
});
