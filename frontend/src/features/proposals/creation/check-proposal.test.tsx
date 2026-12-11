import type { ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { createTaskScope, TaskContext } from '../../../shared/api/scope/task-context';
import { sessionStore } from '../../../shared/storage/session-storage';
import {
  formalCallId,
  formalDiscussion,
  formalEvidence,
  formalRequirementId,
  formalSource,
  formalTaskId,
  formalViewId,
} from '../../../shared/api/resources/formal-check-test-fixtures';
import {
  proposalFixture,
  proposalReceiptFixture,
} from '../../../shared/api/resources/proposal-test-fixtures';
import { ProposalPicker } from './proposal-picker';
import { ProposalRevision } from './proposal-revision';
import type { ProposalView, StartProposal } from '../../../shared/api/resources/proposals';
import { fixtureId } from '../../../shared/api/resources/test-network-fixtures';

const choices = {
  base_version: 2,
  base_digest: formalSource.digest,
  base_head: 'b'.repeat(40),
  observed_head: 'c'.repeat(40),
  requirements: [
    {
      id: formalRequirementId,
      revision: 3,
      code: 'SEC-01',
      title: 'Защищённый вызов справочника',
      text: 'Вызов справочника должен использовать HTTPS.',
      sources: [formalEvidence.source],
      blockers: [],
    },
  ],
  views: [{ id: formalViewId, name: 'Взаимодействия' }],
};
const server = setupServer(
  http.get('/api/tasks/:task/chats/:chat/discussion', () => HttpResponse.json(formalDiscussion)),
  http.get('/api/tasks/:task/chats/:chat/proposal-choices', () => HttpResponse.json(choices)),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterEach(() => {
  server.resetHandlers();
  sessionStore.clear();
});
afterAll(() => server.close());
function show(discussion = formalDiscussion, content?: ReactNode) {
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <TaskContext value={createTaskScope(formalTaskId)}>
        <MemoryRouter initialEntries={['/chats/check?proposal=new']}>
          {content ?? (
            <ProposalPicker
              taskId={formalTaskId}
              chatId={formalDiscussion.chat_id}
              discussion={discussion}
              initiallyOpen
            />
          )}
        </MemoryRouter>
      </TaskContext>
    </QueryClientProvider>,
  );
}

it('opens a bound correction request with the check requirement and view fixed to the exact draft', async () => {
  const commands: Record<string, unknown>[] = [];
  server.use(
    http.post('/api/tasks/:task/chats/:chat/proposals', async ({ request }) => {
      commands.push((await request.json()) as Record<string, unknown>);
      return HttpResponse.json(proposalReceiptFixture());
    }),
  );
  show();
  expect(await screen.findByRole('combobox', { name: 'Требование' })).toBeDisabled();
  expect(screen.getByRole('combobox', { name: 'Логический вид' })).toBeDisabled();
  expect(screen.getByRole('region', { name: 'Основание нового предложения' })).toBeVisible();
  expect(screen.getByRole('textbox', { name: 'Запрос изменения' })).toHaveDisplayValue(
    /У вызова справочника указан HTTP/,
  );
  await userEvent.click(
    screen.getByRole('checkbox', { name: 'Использовать как основание для этого предложения' }),
  );
  await userEvent.click(screen.getByRole('button', { name: 'Получить предложение' }));
  await waitFor(() => expect(commands).toHaveLength(1));
  expect(commands).toEqual([
    expect.objectContaining({
      expected_version: 2,
      expected_digest: formalSource.digest,
      requirement_id: formalRequirementId,
      requirement_revision: 3,
      view_id: formalViewId,
      design_scope: 'interactions',
      interaction_subject_id: formalCallId,
      data_subject_id: null,
    }),
  ]);
  expect(screen.queryByText(formalSource.digest)).not.toBeInTheDocument();
});

it.each([
  { base_version: 3, base_digest: 'd'.repeat(64) },
  { base_version: 2, base_digest: 'e'.repeat(64) },
])('does not retarget a check correction when proposal choices moved to %j', async (changed) => {
  server.use(
    http.get('/api/tasks/:task/chats/:chat/proposal-choices', () =>
      HttpResponse.json({ ...choices, ...changed }),
    ),
  );
  show();
  expect(await screen.findByRole('alert')).toHaveTextContent('Подготовка исправления остановлена');
  await userEvent.click(
    screen.getByRole('checkbox', { name: 'Использовать как основание для этого предложения' }),
  );
  expect(screen.getByRole('button', { name: 'Получить предложение' })).toBeDisabled();
  expect(
    screen.queryByText(/Предложение будет подготовлено к текущему черновику/),
  ).not.toBeInTheDocument();
});

it('keeps the original correction scope when the server detects a snapshot change during submission', async () => {
  const commands: Record<string, unknown>[] = [];
  let changed = false;
  server.use(
    http.get('/api/tasks/:task/chats/:chat/proposal-choices', () =>
      HttpResponse.json(
        changed ? { ...choices, base_version: 3, base_digest: 'f'.repeat(64) } : choices,
      ),
    ),
    http.post('/api/tasks/:task/chats/:chat/proposals', async ({ request }) => {
      commands.push((await request.json()) as Record<string, unknown>);
      changed = true;
      return HttpResponse.json({ code: 'check_fix_context_changed' }, { status: 409 });
    }),
  );
  show();
  await userEvent.click(
    await screen.findByRole('checkbox', {
      name: 'Использовать как основание для этого предложения',
    }),
  );
  await userEvent.click(screen.getByRole('button', { name: 'Получить предложение' }));
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Основание исправления изменилось. Выполните проверки текущей редакции',
  );
  expect(commands).toEqual([
    expect.objectContaining({
      expected_version: 2,
      expected_digest: formalSource.digest,
      requirement_id: formalRequirementId,
      requirement_revision: 3,
      view_id: formalViewId,
      interaction_subject_id: formalCallId,
    }),
  ]);
  await userEvent.click(screen.getByRole('button', { name: 'Обновить основания' }));
  await screen.findByText(/Подготовка исправления остановлена/);
  expect(screen.getByRole('combobox', { name: 'Требование' })).toHaveValue(formalRequirementId);
  expect(screen.getByRole('combobox', { name: 'Требование' })).toBeDisabled();
  expect(screen.getByRole('button', { name: 'Получить предложение' })).toBeDisabled();
  expect(commands).toHaveLength(1);
});

it.each(['missing-requirement', 'different-source'] as const)(
  'does not fall back to an unbound proposal form for %s check context',
  async (condition) => {
    const binding = formalDiscussion.architecture_check!;
    show({
      ...formalDiscussion,
      architecture_check: {
        ...binding,
        check: {
          ...binding.check,
          fix_context: {
            ...binding.check.fix_context,
            ...(condition === 'missing-requirement'
              ? { requirement: null }
              : { source: { ...formalSource, version: 3 } }),
          },
        },
      },
    });
    expect(screen.getByRole('button', { name: 'Предложить изменение' })).toBeDisabled();
    expect(screen.queryByRole('textbox', { name: 'Запрос изменения' })).not.toBeInTheDocument();
    expect(
      await screen.findByText(/Подготовка исправления по этой проверке недоступна/),
    ).toBeVisible();
  },
);

function boundParent(): ProposalView {
  return {
    ...proposalFixture,
    proposal_id: fixtureId('bound-parent'),
    task_id: formalTaskId,
    chat_id: formalDiscussion.chat_id,
    status: 'failed',
    base_version: 2,
    base_digest: formalSource.digest,
    requirement: choices.requirements[0]!,
    view_id: formalViewId,
    design_scope: 'interactions',
    interaction_subject_id: formalCallId,
    data_subject_id: null,
    actions: ['revise'],
  };
}

it('keeps a child correction bound to the original check instead of exposing generic requirement and view choices', async () => {
  const parent = boundParent();
  const commands: Record<string, unknown>[] = [];
  server.use(
    http.post('/api/tasks/:task/chats/:chat/proposals', async ({ request }) => {
      commands.push((await request.json()) as Record<string, unknown>);
      return HttpResponse.json(
        proposalReceiptFixture({
          proposal_id: fixtureId('bound-child'),
          chat_id: parent.chat_id,
          parent_proposal_id: parent.proposal_id,
        }),
      );
    }),
  );
  show(formalDiscussion, <ProposalRevision taskId={formalTaskId} proposal={parent} />);
  expect(await screen.findByRole('combobox', { name: 'Требование' })).toBeDisabled();
  expect(screen.getByRole('combobox', { name: 'Требование' })).toHaveValue(formalRequirementId);
  expect(screen.getByRole('combobox', { name: 'Логический вид' })).toBeDisabled();
  expect(screen.getByRole('region', { name: 'Основание исправления' })).toBeVisible();
  await userEvent.type(
    screen.getByRole('textbox', { name: 'Что исправить' }),
    'Уточнить исправление по исходному замечанию.',
  );
  await userEvent.click(
    screen.getByRole('checkbox', { name: 'Использовать как основание для этого предложения' }),
  );
  await userEvent.click(screen.getByRole('button', { name: 'Получить исправленное предложение' }));
  await waitFor(() => expect(commands).toHaveLength(1));
  expect(commands).toEqual([
    expect.objectContaining({
      parent_proposal_id: parent.proposal_id,
      expected_version: 2,
      expected_digest: formalSource.digest,
      requirement_id: formalRequirementId,
      requirement_revision: 3,
      view_id: formalViewId,
      design_scope: 'interactions',
      interaction_subject_id: formalCallId,
    }),
  ]);
});

it('blocks rebasing a child correction when the bound snapshot has become stale', async () => {
  server.use(
    http.get('/api/tasks/:task/chats/:chat/proposal-choices', () =>
      HttpResponse.json({ ...choices, base_version: 3, base_digest: 'e'.repeat(64) }),
    ),
  );
  show(formalDiscussion, <ProposalRevision taskId={formalTaskId} proposal={boundParent()} />);
  expect(await screen.findByRole('alert')).toHaveTextContent('Подготовка исправления остановлена');
  expect(screen.getByRole('combobox', { name: 'Требование' })).toBeDisabled();
  expect(screen.getByRole('button', { name: 'Получить исправленное предложение' })).toBeDisabled();
});

it('replays an uncertain child command while its discussion context is unavailable without offering a new unbound form', async () => {
  const parent = boundParent();
  const original: StartProposal = {
    operation_id: fixtureId('pending-bound-child'),
    request_text: parent.request_text,
    expected_version: 2,
    expected_digest: formalSource.digest,
    expected_base_head: choices.base_head,
    expected_observed_head: choices.observed_head,
    requirement_id: formalRequirementId,
    requirement_revision: 3,
    view_id: formalViewId,
    confirm_evidence: true,
    parent_proposal_id: parent.proposal_id,
    feedback: 'Уточнить исходное исправление.',
    design_scope: 'interactions',
    data_subject_id: null,
    interaction_subject_id: formalCallId,
    source_sketch_id: null,
  };
  sessionStore.set(
    `pending-proposal:${formalTaskId}:${parent.chat_id}:${parent.proposal_id}`,
    JSON.stringify(original),
  );
  const commands: unknown[] = [];
  server.use(
    http.get('/api/tasks/:task/chats/:chat/discussion', () =>
      HttpResponse.json({ code: 'storage_unavailable' }, { status: 503 }),
    ),
    http.post('/api/tasks/:task/chats/:chat/proposals', async ({ request }) => {
      commands.push(await request.json());
      return HttpResponse.json(
        proposalReceiptFixture({ chat_id: parent.chat_id, parent_proposal_id: parent.proposal_id }),
      );
    }),
  );
  show(formalDiscussion, <ProposalRevision taskId={formalTaskId} proposal={parent} />);
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Не удалось открыть закреплённое основание',
  );
  expect(screen.queryByRole('textbox', { name: 'Запрос изменения' })).not.toBeInTheDocument();
  expect(
    screen.getByText('Исходный запрос относится к черновику №2. Повтор сохраняет его основание.'),
  ).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Проверить / повторить предложение' }));
  await waitFor(() => expect(commands).toEqual([original]));
});
