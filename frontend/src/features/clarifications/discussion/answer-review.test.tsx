import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { fixtureId } from '../../../shared/api/resources/test-network-fixtures';
import {
  reviewCommand,
  type Review,
  type ReviewCommand,
  type ReviewEvent,
} from '../../../shared/api/resources/answer-review';
import type { DiscussionBinding } from '../../../shared/api/resources/discussions';
import { sessionStore } from '../../../shared/storage/session-storage';
import { AnswerReviewCard } from './answer-review';

const proposal: Extract<ReviewEvent, { kind: 'answer' }> = {
  kind: 'answer',
  operation_id: fixtureId('operation'),
  proposal_id: fixtureId('proposal'),
  version: 1,
  author_id: fixtureId('author'),
  author: 'Архитектор',
  created_at: '2026-12-15T00:00:00Z',
  previous_id: null,
  message_ids: [fixtureId('user'), fixtureId('reply')],
  origin: 'model',
  model: 'fake',
  answer: { text: 'Серверный текст', basis: 'Серверное основание' },
};
const binding: DiscussionBinding = {
  chat_id: fixtureId('chat'),
  kind: 'question',
  title: 'Каков срок?',
  analysis_id: fixtureId('run'),
  history_id: fixtureId('run'),
  requirement_id: null,
  version_id: null,
  fragment_id: null,
  version_ids: [],
  decision_id: null,
  draft_version: null,
  model_source: null,
  model_subject_id: null,
  model_view_id: null,
  model_design_scope: null,
  backlink: '/questions',
  question: {
    kind: 'question',
    run_id: fixtureId('run'),
    question_id: fixtureId('question'),
    revision: 1,
  },
};
let review: Review;
let status = 409;
const commands: ReviewCommand[] = [];
const endpoint = `/api/chats/${fixtureId('chat')}/answer-review`;
const server = setupServer(
  http.get('/api/chats/:chat/discussion', ({ params }) =>
    HttpResponse.json({ ...binding, chat_id: params['chat'] }),
  ),
  http.get('/api/chats/:chat/answer-review', () => HttpResponse.json(review)),
  http.post(endpoint, async ({ request }) => {
    const body: unknown = await request.json();
    const command = reviewCommand.parse(body);
    expect(command).toEqual(body);
    commands.push(command);
    return HttpResponse.json({ detail: 'answer_review_changed' }, { status });
  }),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterAll(() => server.close());
afterEach(() => {
  server.resetHandlers();
  sessionStore.clear();
  commands.length = 0;
  status = 409;
});

function show(userText?: string) {
  review = {
    chat_id: fixtureId('chat'),
    events: [proposal],
    current_basis: true,
    last_message_id: fixtureId('reply'),
  };
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const content = (
    running = false,
    chatId = fixtureId('chat'),
    lastMessage = fixtureId('reply'),
  ) => (
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <AnswerReviewCard
          userText={userText}
          chatId={chatId}
          lastMessage={lastMessage}
          closed={false}
          running={running}
        />
      </MemoryRouter>
    </QueryClientProvider>
  );
  return { ...render(content()), content, refresh: () => client.invalidateQueries() };
}
it('offers a manual review of the architect’s own message after an inaccurate model quote', async () => {
  server.use(
    http.post(endpoint, () =>
      HttpResponse.json({ code: 'answer_support_missing_quote' }, { status: 409 }),
    ),
  );
  const view = show('Срок согласован, 7 суток с момента создания копии.');
  review = { ...review, events: [] };
  await view.refresh();
  await userEvent.click(await screen.findByRole('button', { name: 'Подготовить ответ' }));
  expect(await screen.findByText(/Модель сослалась на неточную цитату/)).toBeVisible();
  const manual = screen.getByRole('link', { name: /Проверить свой текст в вопросе/ });
  expect(manual.getAttribute('href')).toMatch(/\/questions$/u);
  expect(screen.queryByText(/Команда не выполнена/)).not.toBeInTheDocument();
});

async function edit() {
  await userEvent.click(await screen.findByRole('button', { name: 'Исправить' }));
  await userEvent.clear(screen.getByLabelText('Ответ со всеми условиями'));
  await userEvent.type(screen.getByLabelText('Ответ со всеми условиями'), 'Мой срок и условия');
  await userEvent.clear(screen.getByLabelText('Основание'));
  await userEvent.type(screen.getByLabelText('Основание'), 'Моё основание');
}
function expectEdit() {
  expect(screen.getByLabelText('Ответ со всеми условиями')).toHaveValue('Мой срок и условия');
  expect(screen.getByLabelText('Основание')).toHaveValue('Моё основание');
}
it('retains text and basis after a definitive refusal and remount', async () => {
  const view = show();
  await edit();
  await userEvent.click(screen.getByRole('button', { name: 'Создать новую редакцию' }));
  await screen.findByText(/Команда не выполнена/);
  expectEdit();
  view.rerender(view.content(true));
  view.rerender(view.content());
  await screen.findByLabelText('Ответ со всеми условиями');
  expectEdit();
  expect(commands).toHaveLength(1);
});
it('retains a rejection reason after a definitive error', async () => {
  show();
  await userEvent.click(await screen.findByRole('button', { name: 'Отклонить предложение' }));
  await userEvent.type(screen.getByLabelText('Причина отказа'), 'Не учтено исключение');
  await userEvent.click(screen.getByRole('button', { name: 'Подтвердить отказ' }));
  await screen.findByText(/Команда не выполнена/);
  expect(screen.getByLabelText('Причина отказа')).toHaveValue('Не учтено исключение');
});
it('keeps a draft during another message, generation and completion without allowing its application', async () => {
  const view = show();
  await edit();
  review = { ...review, last_message_id: null };
  view.rerender(view.content(true, fixtureId('chat'), fixtureId('new-reply')));
  await screen.findByLabelText('Ответ со всеми условиями');
  expectEdit();
  review = { ...review, last_message_id: fixtureId('new-reply') };
  view.rerender(view.content(false, fixtureId('chat'), fixtureId('new-reply')));
  await screen.findByRole('button', { name: 'Подготовить ответ' });
  expectEdit();
  expect(screen.getByRole('button', { name: 'Создать новую редакцию' })).toBeDisabled();
  expect(commands).toHaveLength(0);
});
it('shows a remote revision conflict while retaining the old draft before and after explicit selection', async () => {
  const view = show();
  await edit();
  review = {
    ...review,
    events: [
      proposal,
      {
        ...proposal,
        version: 2,
        proposal_id: fixtureId('remote-proposal'),
        operation_id: fixtureId('remote-operation'),
        previous_id: proposal.proposal_id,
        answer: { text: 'Чужая новая редакция', basis: 'Чужое основание' },
      },
    ],
  };
  await view.refresh();
  await screen.findByText(/Появилась новая редакция/);
  expectEdit();
  expect(screen.getByRole('button', { name: 'Создать новую редакцию' })).toBeDisabled();
  await userEvent.click(screen.getByRole('button', { name: 'Показать новую редакцию' }));
  expectEdit();
  expect(screen.getByText('Чужая новая редакция')).toBeVisible();
  expect(commands).toHaveLength(0);
});
it('keeps a stale basis draft readable and keeps drafts separate by chat', async () => {
  const view = show();
  await edit();
  review = { ...review, current_basis: false };
  await view.refresh();
  await screen.findByText(/Основание изменилось/);
  expectEdit();
  expect(screen.getByRole('button', { name: 'Создать новую редакцию' })).toBeDisabled();
  view.rerender(view.content(false, fixtureId('other-chat')));
  await waitFor(() =>
    expect(screen.queryByDisplayValue('Мой срок и условия')).not.toBeInTheDocument(),
  );
  view.rerender(view.content());
  await screen.findByLabelText('Ответ со всеми условиями');
  expectEdit();
});
it('retries an unknown outcome with the original ID and payload despite further draft edits and remount', async () => {
  status = 503;
  const view = show();
  await edit();
  await userEvent.click(screen.getByRole('button', { name: 'Создать новую редакцию' }));
  await screen.findByText('Результат команды пока неизвестен.');
  await userEvent.type(screen.getByLabelText('Ответ со всеми условиями'), ' — ещё правлю');
  view.unmount();
  const next = show();
  const retry = await screen.findByRole('button', { name: 'Проверить и повторить команду' });
  await waitFor(() => expect(retry).toBeEnabled());
  await userEvent.click(retry);
  await waitFor(() => expect(commands).toHaveLength(2));
  expect(commands[1]).toEqual(commands[0]);
  expect(screen.getByLabelText('Ответ со всеми условиями')).toHaveValue(
    'Мой срок и условия — ещё правлю',
  );
  next.unmount();
});

it('attributes the verification receipt to the current operation author and shows its confirmed outcome', async () => {
  const applied: Extract<ReviewEvent, { kind: 'applied' }> = {
    kind: 'applied',
    operation_id: fixtureId('verify'),
    proposal_id: proposal.proposal_id,
    version: 2,
    author_id: fixtureId('verifier'),
    author: 'Проверяющий',
    created_at: '2026-12-16T12:00:00Z',
    receipt: {
      operation_id: fixtureId('verify'),
      run_id: fixtureId('run'),
      question_id: fixtureId('question'),
      question_revision: 1,
      decision_id: fixtureId('decision'),
      kind: 'assumption',
      text: 'AD только в офисе',
      basis: 'Проверяемая гипотеза',
      author_id: fixtureId('original-author'),
      author: 'Первоначальный автор',
      created_at: '2026-12-14T00:00:00Z',
      requirement_ids: [],
      source_versions: [],
      assumption: {
        responsible: 'Иван',
        verification_condition: '20 входов',
        consequences: 'Задержка',
        mitigation: 'Пилот',
      },
      risk_id: fixtureId('risk'),
      resolution: 'confirmed',
      resolution_reason: 'Пилот: 20 успешных входов',
      revision: 3,
      resolved_by: fixtureId('verifier'),
      resolved_author: 'Проверяющий',
      resolved_at: '2026-12-16T12:00:00Z',
      revision_author_id: fixtureId('editor'),
      revision_author: 'Редактор',
      previous_revisions: [],
    },
  };
  server.use(
    http.get('/api/extractions/:run/clarifications', () =>
      HttpResponse.json({
        run_id: fixtureId('run'),
        history_id: fixtureId('run'),
        decisions: [applied.receipt],
      }),
    ),
  );
  const view = show();
  review = { ...review, events: [applied] };
  await view.refresh();
  expect(await screen.findByText('Допущение сохранено · Проверяющий')).toBeVisible();
  expect(
    screen.getByText('Статус в квитанции · Подтверждено результатом проверки · редакция решения 3'),
  ).toBeVisible();
  expect(screen.getByText('Основание проверки · Пилот: 20 успешных входов')).toBeVisible();
});
