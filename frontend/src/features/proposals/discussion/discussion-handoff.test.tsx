import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import {
  proposalChoicesFixture,
  proposalProgressFixture,
  proposalReceiptFixture,
} from '../../../shared/api/resources/proposal-test-fixtures';
import { fixtureId, fixtureHash } from '../../../shared/api/resources/test-network-fixtures';
import { startProposalSchema, type StartProposal } from '../../../shared/api/resources/proposals';
import { createTaskScope, TaskContext } from '../../../shared/api/scope/task-context';
import { sessionStore } from '../../../shared/storage/session-storage';
import { ProposalCard } from '../review/proposal-card';
import { DiscussionHandoff } from './discussion-handoff';
import { addendum, discussionProposal, review } from './discussion-test-fixtures';

const { task_id: taskId, chat_id: chatId, proposal_id: proposalId } = discussionProposal;
const root = '/api/tasks/' + taskId;
const path = root + '/chats/' + chatId;
const commands: StartProposal[] = [];
const server = setupServer(
  http.get(path + '/proposal-choices', () => HttpResponse.json(proposalChoicesFixture)),
  http.get(root + '/document-versions/' + fixtureId('version') + '/addendums', () =>
    HttpResponse.json([addendum]),
  ),
  http.post(path + '/proposals', async ({ request }) => {
    commands.push(startProposalSchema.parse(await request.json()));
    return HttpResponse.json(proposalReceiptFixture());
  }),
  http.get(root + '/proposals/' + proposalId + '/status', () =>
    HttpResponse.json(proposalProgressFixture('rejected')),
  ),
  http.get(root + '/proposals/' + proposalId, () =>
    HttpResponse.json({
      ...discussionProposal,
      status: 'rejected',
      actions: ['revise'],
      reason: 'Нужна правка',
    }),
  ),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterAll(() => server.close());
afterEach(() => {
  server.resetHandlers();
  commands.length = 0;
  sessionStore.clear();
});
function show(content = <DiscussionHandoff review={review} chatId={chatId} />) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const scope = createTaskScope(taskId);
  return render(
    <QueryClientProvider client={client}>
      <TaskContext.Provider value={scope}>
        <MemoryRouter>{content}</MemoryRouter>
      </TaskContext.Provider>
    </QueryClientProvider>,
  );
}
const confirm = 'Использовать как основание для этого предложения';
const requestText = 'Назначить хранение';
async function choose() {
  await userEvent.click(screen.getByRole('button', { name: 'Передать в архитектуру' }));
  await userEvent.type(screen.getByLabelText('Запрос изменения'), requestText);
  await userEvent.selectOptions(
    await screen.findByRole('combobox', { name: 'Логический вид' }),
    fixtureId('view'),
  );
  await userEvent.selectOptions(
    screen.getByRole('combobox', { name: 'Дополнение к BRD' }),
    addendum.id,
  );
}

it('keeps only the selected approved pins and replays an interrupted handoff verbatim after reload', async () => {
  server.use(
    http.post(path + '/proposals', async ({ request }) => {
      commands.push(startProposalSchema.parse(await request.json()));
      return commands.length === 1
        ? HttpResponse.error()
        : HttpResponse.json(proposalReceiptFixture());
    }),
  );
  const mounted = show();
  await choose();
  expect(screen.getByText('Базовый срок — 90 дней.')).toBeVisible();
  expect(screen.getByText('Хранить рабочие данные до 45 дней.')).toBeVisible();
  expect(screen.getByText(addendum.text)).toBeVisible();
  expect(screen.queryByText(/Старая редакция/)).not.toBeInTheDocument();
  expect(screen.getByRole('combobox', { name: 'Требование' })).toBeDisabled();
  expect(screen.getByRole('button', { name: 'Получить предложение' })).toBeDisabled();
  await userEvent.click(screen.getByLabelText(confirm));
  await userEvent.click(screen.getByRole('button', { name: 'Получить предложение' }));
  await screen.findByRole('button', { name: 'Проверить / повторить предложение' });
  expect(commands).toHaveLength(1);
  expect(commands[0]).toMatchObject({
    expected_digest: fixtureHash('base'),
    expected_version: 7,
    expected_base_head: 'a'.repeat(40),
    expected_observed_head: 'b'.repeat(40),
    request_text: requestText,
    requirement_id: fixtureId('requirement'),
    requirement_revision: 3,
    view_id: fixtureId('view'),
    design_scope: 'component_responsibility',
    confirm_evidence: true,
    discussion: {
      refinement_id: fixtureId('approved'),
      revision: 3,
      run_id: fixtureId('run'),
      requirement_id: fixtureId('requirement'),
      decisions: [{ decision_id: fixtureId('decision'), revision: 4 }],
      addendum_id: fixtureId('addendum'),
      addendum_sha256: fixtureHash('addendum'),
    },
  });
  mounted.unmount();
  show();
  expect(await screen.findByLabelText('Запрос изменения')).toHaveValue(requestText);
  expect(screen.getByLabelText('Дополнение к BRD')).toHaveValue(addendum.id);
  await userEvent.click(screen.getByRole('button', { name: 'Проверить / повторить предложение' }));
  expect(await screen.findByRole('link', { name: 'Открыть предложение' })).toHaveAttribute(
    'href',
    `/tasks/${taskId}/proposals/${proposalId}`,
  );
  expect(commands).toEqual([commands[0], commands[0]]);
});

it('preserves the chosen snapshot and text after a conflict until the architect explicitly adopts the new base', async () => {
  server.use(
    http.post(path + '/proposals', async ({ request }) => {
      commands.push(startProposalSchema.parse(await request.json()));
      return HttpResponse.json({ code: 'proposal_verification_changed' }, { status: 409 });
    }),
  );
  const mounted = show();
  await choose();
  await userEvent.click(screen.getByLabelText(confirm));
  await userEvent.click(screen.getByLabelText(/Использовать решение/));
  expect(screen.getByLabelText(confirm)).not.toBeChecked();
  await userEvent.click(screen.getByLabelText(confirm));
  await userEvent.click(screen.getByRole('button', { name: 'Получить предложение' }));
  expect(await screen.findByText('Изменился результат проверки допущения.')).toBeVisible();
  expect(commands[0]?.discussion?.decisions).toEqual([]);
  mounted.unmount();
  server.use(
    http.get(path + '/proposal-choices', () =>
      HttpResponse.json({
        ...proposalChoicesFixture,
        base_version: 8,
        base_digest: fixtureHash('other'),
      }),
    ),
  );
  show(
    <DiscussionHandoff
      review={{ ...review, last_message_id: fixtureId('later') }}
      chatId={chatId}
    />,
  );
  expect(await screen.findByText(/Выбран черновик №7/)).toBeVisible();
  expect(screen.getByLabelText('Запрос изменения')).toHaveValue(requestText);
  expect(screen.getByLabelText('Дополнение к BRD')).toHaveValue(addendum.id);
  expect(screen.getByLabelText(/Использовать решение/)).not.toBeChecked();
  await userEvent.click(screen.getByRole('button', { name: 'Перейти к текущему черновику' }));
  expect(screen.getByLabelText('Логический вид')).toHaveValue(fixtureId('view'));
  expect(screen.getByLabelText(confirm)).not.toBeChecked();
  expect(commands).toHaveLength(1);
});

it('shows both projections, exact diff, risks and pins, then corrects a rejected variant on its original basis', async () => {
  show(<ProposalCard taskId={taskId} messageId={proposalId} />);
  expect(await screen.findByText('Данные и потоки · A-02/A-03')).toBeVisible();
  expect(screen.getByText('Системы и вызовы · A-04/A-05')).toBeVisible();
  expect(screen.getByRole('region', { name: 'Согласованность проекций' })).toBeVisible();
  expect(screen.getByText('Загрузчик отвечает за R-01.')).toBeVisible();
  expect(screen.getByText('Пилот ограничен 45 днями.')).toBeVisible();
  expect(screen.getByText(addendum.text)).toBeVisible();
  expect(screen.getByRole('link', { name: 'Рассмотреть меры снижения отдельно' })).toHaveAttribute(
    'href',
    `/tasks/${taskId}/questions?run=${fixtureId('run')}&tab=risks&risk=${fixtureId('risk')}`,
  );
  expect(screen.queryByRole('button', { name: 'Принять в черновик' })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Уточнить после отказа' }));
  expect(screen.getByLabelText('Запрос изменения')).toHaveValue(discussionProposal.request_text);
  await userEvent.type(screen.getByLabelText('Что исправить'), 'Учесть ограничения пилота');
  await userEvent.click(await screen.findByLabelText(confirm));
  await userEvent.click(screen.getByRole('button', { name: 'Получить исправленное предложение' }));
  await waitFor(() => expect(commands).toHaveLength(1));
  expect(commands[0]).toMatchObject({
    parent_proposal_id: proposalId,
    feedback: 'Учесть ограничения пилота',
    expected_version: 7,
    discussion: discussionProposal.discussion?.selection,
  });
});

it('retains a local correction for copying if the proposal goes stale before reload', async () => {
  const view = show(<ProposalCard taskId={taskId} messageId={proposalId} />);
  await userEvent.click(await screen.findByRole('button', { name: 'Уточнить после отказа' }));
  await userEvent.type(screen.getByLabelText('Что исправить'), 'Локальная правка');
  view.unmount();
  server.use(
    http.get(root + '/proposals/' + proposalId + '/status', () =>
      HttpResponse.json(proposalProgressFixture('stale')),
    ),
    http.get(root + '/proposals/' + proposalId, () =>
      HttpResponse.json({
        ...discussionProposal,
        status: 'stale',
        actions: [],
        diagnostics: ['proposal_risk_changed'],
      }),
    ),
  );
  show(<ProposalCard taskId={taskId} messageId={proposalId} />);
  expect(await screen.findByText('Изменился риск допущения или меры его снижения.')).toBeVisible();
  const feedback = screen.getByLabelText('Прежняя правка');
  expect(feedback).toHaveValue('Локальная правка');
  expect(feedback).toHaveAttribute('readonly');
  expect(
    screen.getByRole('link', { name: 'Проверить основания и подготовить новую редакцию' }),
  ).toHaveAttribute('href', `/tasks/${taskId}/chats/${chatId}`);
  expect(
    screen.queryByRole('button', { name: 'Получить исправленное предложение' }),
  ).not.toBeInTheDocument();
  expect(commands).toEqual([]);
});

it('keeps a draft on its chosen refinement when another tab approves a later version', async () => {
  const mounted = show();
  await choose();
  mounted.unmount();
  const previous = review.events[0]!;
  const next = { ...previous.receipt!, id: fixtureId('later-refinement'), revision: 4 };
  const updated = {
    ...review,
    basis: { ...review.basis, previous_id: next.id },
    events: [
      ...review.events,
      { ...previous, version: 3, operation_id: fixtureId('later-approval'), receipt: next },
    ],
  };
  show(<DiscussionHandoff review={updated} chatId={chatId} />);
  expect(await screen.findByText(/Согласованное требование · редакция №3/)).toBeVisible();
  expect(screen.getByLabelText('Запрос изменения')).toHaveValue(requestText);
  await userEvent.click(await screen.findByLabelText(confirm));
  expect(screen.getByRole('button', { name: 'Получить предложение' })).toBeDisabled();
  await userEvent.click(
    screen.getByRole('button', { name: 'Перейти к согласованной редакции №4' }),
  );
  expect(screen.getByText(/Согласованное требование · редакция №4/)).toBeVisible();
  expect(screen.getByLabelText('Запрос изменения')).toHaveValue('');
  expect(commands).toEqual([]);
});

it('keeps local feedback on a superseded card until the architect follows the child link', async () => {
  const childId = fixtureId('other-architect');
  server.use(
    http.get(root + '/proposals/' + proposalId + '/status', () =>
      HttpResponse.json(proposalProgressFixture('ready')),
    ),
    http.get(root + '/proposals/' + proposalId, () =>
      HttpResponse.json({ ...discussionProposal, status: 'ready', actions: ['revise'] }),
    ),
  );
  show(<ProposalCard taskId={taskId} messageId={proposalId} />);
  await userEvent.click(await screen.findByRole('button', { name: 'Исправить' }));
  await userEvent.type(screen.getByLabelText('Что исправить'), 'Проверить границы пилота');
  server.use(
    http.get(root + '/proposals/' + proposalId + '/status', () =>
      HttpResponse.json(proposalProgressFixture('superseded')),
    ),
    http.get(root + '/proposals/' + proposalId, () =>
      HttpResponse.json({ ...discussionProposal, status: 'superseded', actions: [] }),
    ),
    http.get(root + '/proposals', () =>
      HttpResponse.json([
        { ...discussionProposal, proposal_id: childId, parent_proposal_id: proposalId },
      ]),
    ),
  );
  await userEvent.click(screen.getByRole('button', { name: 'Обновить предложение' }));
  const local = await screen.findByLabelText('Прежняя правка');
  expect(local).toHaveValue('Проверить границы пилота');
  expect(local).toHaveAttribute('readonly');
  expect(
    await screen.findByRole('link', { name: 'Открыть исправленное предложение' }),
  ).toHaveAttribute('href', '/tasks/' + taskId + '/proposals/' + childId);
  expect(commands).toEqual([]);
});
