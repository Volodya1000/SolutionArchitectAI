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
import { proposalReceiptFixture } from '../../../shared/api/resources/proposal-test-fixtures';
import { ProposalPicker } from './proposal-picker';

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
  http.get('/api/tasks/:task/chats/:chat/proposal-choices', () => HttpResponse.json(choices)),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterEach(() => {
  server.resetHandlers();
  sessionStore.clear();
});
afterAll(() => server.close());
function show(discussion = formalDiscussion) {
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <TaskContext value={createTaskScope(formalTaskId)}>
        <MemoryRouter initialEntries={['/chats/check?proposal=new']}>
          <ProposalPicker
            taskId={formalTaskId}
            chatId={formalDiscussion.chat_id}
            discussion={discussion}
            initiallyOpen
          />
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
