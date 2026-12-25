import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter, Route, Routes } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import {
  proposalFixture,
  proposalProgressFixture,
  proposalReceiptFixture,
} from '../../../shared/api/resources/proposal-test-fixtures';
import {
  firstDesignSchema,
  type ProposalView,
  type StartFirstDesign,
} from '../../../shared/api/resources/proposals';
import { fixtureHash, fixtureId } from '../../../shared/api/resources/test-network-fixtures';
import { createTaskScope, TaskContext } from '../../../shared/api/scope/task-context';
import { sessionStore } from '../../../shared/storage/session-storage';
import { ProposalCard } from './proposal-card';

const { task_id: taskId, chat_id: chatId, proposal_id: failedId } = proposalFixture;
const nextId = fixtureId('next');
const parentId = fixtureId('parent');
const instruction = 'Проверять opensAt и closesAt, остальные связи сохранить.';
const previous = {
  source: 'draft' as const,
  replaces_draft: true,
  instruction: 'Обновить архитектуру по выбранным требованиям',
  objects: [],
  links: [],
  decisions: ['Сервис проверяет часы работы.'],
};
const basis = {
  run_id: fixtureId('analysis-v2'),
  cycle: 2,
  resume_version: 3,
  digest: fixtureHash('analysis-v2'),
  namespace: failedId,
  title: 'Принятый анализ',
  previous,
};
const failed: ProposalView = {
  ...proposalFixture,
  design_scope: 'initial_architecture',
  status: 'failed',
  request_text: previous.instruction,
  review_digest: null,
  requirement: basis,
  actions: [],
  alternative: null,
  rationale: null,
  diff: [],
  diagnostics: ['budget_exhausted evidence_invalid missing_explicit_call'],
};
const revision: ProposalView = {
  ...failed,
  parent_proposal_id: parentId,
  status: 'interrupted',
  request_text: instruction,
  diagnostics: ['execution_interrupted'],
  requirement: {
    ...basis,
    previous: { ...previous, source: 'proposal', instruction },
    replaced_draft: previous,
  },
};
const parent: ProposalView = {
  ...failed,
  status: 'ready',
  proposal_id: parentId,
  message_id: parentId,
  actions: ['revise', 'accept'],
  requirement: { ...basis, namespace: parentId },
  review_digest: fixtureHash('parent-review'),
  diagnostics: [],
};
const base = '/api/tasks/' + taskId;
const submit = base + '/chats/' + chatId + '/proposals';
const destination = '/tasks/' + taskId + '/proposals/';
const server = setupServer();
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterEach(() => {
  server.resetHandlers();
  sessionStore.clear();
});
afterAll(() => server.close());

function openCard(proposal: ProposalView) {
  server.use(
    http.get(base + '/proposals/' + failedId, () => HttpResponse.json(proposal)),
    http.get(base + '/proposals/' + failedId + '/status', () =>
      HttpResponse.json(proposalProgressFixture(proposal.status)),
    ),
  );
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TaskContext value={createTaskScope(taskId)}>
        <MemoryRouter initialEntries={[destination + failedId]}>
          <Routes>
            <Route
              path={destination + failedId}
              element={<ProposalCard taskId={taskId} messageId={failedId} standalone />}
            />
            <Route path={destination + nextId} element={<h1>Новый вариант</h1>} />
          </Routes>
        </MemoryRouter>
      </TaskContext>
    </QueryClientProvider>,
  );
}

const retry = 'Повторить генерацию';
const recovery = 'Проверить / повторить запрос проекта';
const receipt = proposalReceiptFixture({ proposal_id: nextId, status: 'running' });
const expected = {
  design_scope: 'initial_architecture',
  expected_version: 7,
  expected_digest: fixtureHash('base'),
  expected_base_head: 'a'.repeat(40),
  expected_observed_head: 'b'.repeat(40),
  analysis_digest: fixtureHash('analysis-v2'),
  replace_existing: true,
  confirm_evidence: true,
  selection: null,
};
it('retries only on request and replays a lost receipt once on the same discussion and revision', async () => {
  const sent: StartFirstDesign[] = [];
  server.use(
    http.post(submit, async ({ request }) => {
      sent.push(firstDesignSchema.parse(await request.json()));
      return sent.length === 1 ? HttpResponse.error() : HttpResponse.json(receipt);
    }),
  );
  const first = openCard(failed);
  const button = await screen.findByRole('button', { name: retry });
  expect(
    screen.getByRole('heading', { level: 2, name: 'Не удалось подготовить предложение' }),
  ).toBeVisible();
  expect(screen.getByText(/без вашего подтверждения/iu)).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Принять в черновик' })).not.toBeInTheDocument();
  expect(sent).toHaveLength(0);
  await userEvent.click(button);
  expect(await screen.findByRole('button', { name: recovery })).toBeEnabled();
  expect(sent).toMatchObject([expected]);
  expect(sent[0]?.change).toBeUndefined();
  first.unmount();

  const reopened = openCard(failed);
  const replay = await screen.findByRole('button', { name: recovery });
  expect(screen.queryByRole('button', { name: retry })).not.toBeInTheDocument();
  await userEvent.click(replay);
  expect(await screen.findByRole('heading', { name: 'Новый вариант' })).toBeVisible();
  expect(sent).toHaveLength(2);
  expect(sent[1]).toEqual(sent[0]);
  reopened.unmount();

  openCard(failed);
  expect(await screen.findByRole('link', { name: 'Открыть повторный запрос' })).toHaveAttribute(
    'href',
    destination + nextId,
  );
  expect(screen.queryByRole('button', { name: retry })).not.toBeInTheDocument();
  expect(sent).toHaveLength(2);
});

it('preserves the architect’s objection and the exact reviewed parent when retrying a revision', async () => {
  const sent: StartFirstDesign[] = [];
  server.use(
    http.get(base + '/proposals/' + parentId, () => HttpResponse.json(parent)),
    http.post(submit, async ({ request }) => {
      sent.push(firstDesignSchema.parse(await request.json()));
      return HttpResponse.json({ ...receipt, parent_proposal_id: parentId });
    }),
  );
  openCard(revision);
  const button = await screen.findByRole('button', { name: retry });
  const back = screen
    .getAllByRole('link')
    .filter((link) => link.getAttribute('href') === destination + parentId);
  expect(back).toHaveLength(1);
  expect(screen.getByRole('heading', { name: instruction })).toBeVisible();
  await userEvent.click(button);
  expect(await screen.findByRole('heading', { name: 'Новый вариант' })).toBeVisible();
  expect(sent).toMatchObject([
    {
      ...expected,
      change: {
        parent_id: parentId,
        review_digest: fixtureHash('parent-review'),
        instruction,
      },
    },
  ]);
});

it('does not restart a correction when its parent was superseded', async () => {
  server.use(
    http.get(base + '/proposals/' + parentId, () =>
      HttpResponse.json({ ...parent, status: 'superseded', actions: [] }),
    ),
  );
  openCard(revision);
  expect(await screen.findByText(/предыдущий вариант уже рассмотрен/iu)).toBeVisible();
  expect(screen.queryByRole('button', { name: retry })).not.toBeInTheDocument();
  expect(screen.getByRole('link', { name: /открыть предыдущий вариант/iu })).toHaveAttribute(
    'href',
    destination + parentId,
  );
});

it('returns to the same analysis after a definite base conflict without offering a stale replay', async () => {
  server.use(
    http.post(submit, () => HttpResponse.json({ code: 'proposal_base_changed' }, { status: 409 })),
  );
  openCard(failed);
  await userEvent.click(await screen.findByRole('button', { name: retry }));
  expect(await screen.findByRole('alert')).toHaveTextContent('База предложения изменилась');
  expect(screen.queryByRole('button', { name: retry })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: recovery })).not.toBeInTheDocument();
  expect(screen.getByRole('link', { name: /сверить требования/iu })).toHaveAttribute(
    'href',
    '/tasks/' + taskId + '/proposals?run=' + basis.run_id + '&cycle=2&resume=3',
  );
});

it('restores a cancelled first-generation request without replacing a draft', async () => {
  const sent: StartFirstDesign[] = [];
  server.use(
    http.post(submit, async ({ request }) => {
      sent.push(firstDesignSchema.parse(await request.json()));
      return HttpResponse.json(receipt);
    }),
  );
  openCard({
    ...failed,
    request_text: 'Первый проект по принятому анализу',
    status: 'cancelled',
    diagnostics: [],
    requirement: { ...basis, previous: null },
  });
  await userEvent.dblClick(await screen.findByRole('button', { name: retry }));
  expect(await screen.findByRole('heading', { name: 'Новый вариант' })).toBeVisible();
  expect(sent).toMatchObject([{ ...expected, replace_existing: false }]);
  expect(sent[0]?.change).toBeUndefined();
});

it('verifies the original parent after a read failure and does not reuse another discussion', async () => {
  const url = base + '/proposals/' + parentId;
  server.use(http.get(url, () => HttpResponse.error()));
  openCard(revision);
  const verify = await screen.findByRole('button', { name: 'Проверить предыдущий вариант' });
  expect(screen.queryByRole('button', { name: retry })).not.toBeInTheDocument();
  server.use(http.get(url, () => HttpResponse.json({ ...parent, chat_id: fixtureId('other') })));
  await userEvent.click(verify);
  expect(await screen.findByText(/недоступен для исправления/iu)).toBeVisible();
  expect(screen.queryByRole('button', { name: retry })).not.toBeInTheDocument();
});
