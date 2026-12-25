import {
  emptyChecks,
  emptyOverview,
  fixtureId,
} from '../../shared/api/resources/test-network-fixtures';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it, vi } from 'vitest';
import { type Snapshot } from '../../shared/api/contracts/chat-contracts';
import {
  proposalChoicesFixture,
  proposalFixture,
  proposalProgressFixture,
} from '../../shared/api/resources/proposal-test-fixtures';
import { sketchFixture } from '../../shared/api/resources/sketch-test-fixtures';
import { scopeKey } from '../../shared/api/scope/task-address';
import { sessionStore } from '../../shared/storage/session-storage';
import { Chat } from './chat';

const empty: Snapshot = {
  chat: {
    id: fixtureId('a'),
    task_id: fixtureId('task'),
    title: 'Чат',
    pinned: false,
    discussion_kind: null,
    title_revision: 0,
    title_state: 'manual',
    state: 'open',
    state_revision: 0,
    created_at: '2026-11-26T00:00:00Z',
  },
  messages: [],
  runs: [],
};
let snapshot = empty;
function acceptQuestion() {
  const run = {
    config_digest: 'test-config',
    created_at: '2026-01-01T00:00:00Z',

    id: fixtureId('run'),
    chat_id: fixtureId('a'),
    assistant_message_id: fixtureId('answer'),
    status: 'completed' as const,
    sequence: 2,
    content: 'Сохранённый ответ',
    incomplete: false,
    error_code: null,
    model: 'fake-chat',
    source_check: false,
  };
  snapshot = {
    ...empty,
    messages: [
      {
        id: fixtureId('question'),
        role: 'user',
        content: 'Вопрос',
        position: 1,
        incomplete: false,
      },
      {
        id: fixtureId('answer'),
        role: 'assistant',
        content: 'Сохранённый ответ',
        position: 2,
        incomplete: false,
      },
    ],
    runs: [run],
  };
  return run;
}

const server = setupServer(
  http.get('/api/tasks/:task/architecture-checks/runs', () => HttpResponse.json(emptyChecks)),
  http.get('/api/tasks/:task/overview', ({ params }) =>
    HttpResponse.json(emptyOverview(String(params.task), 'Отчётность')),
  ),
  http.get(`/api/chats/${fixtureId('a')}`, () => HttpResponse.json(snapshot)),
  http.get('/api/chats/:id/discussion', () => HttpResponse.json(null)),
  http.get('/api/tasks/:task/architecture-draft', () => new HttpResponse(null, { status: 404 })),
  http.get('/api/tasks/:task/diagram-sources', () => HttpResponse.json([])),
  http.get('/api/tasks/:task/chats/:chat/diagrams', () => HttpResponse.json([])),
  http.get('/api/tasks/:task/chats/:chat/proposals', () => HttpResponse.json([])),
  http.get('/api/tasks/:task/chats/:chat/sketches', () => HttpResponse.json([])),
);

it('keeps separate drafts but exposes only the chosen action and its instructions', async () => {
  server.use(
    http.get('/api/tasks/:task/diagram-sources', () =>
      HttpResponse.json([{ source: sketchFixture.source, created_at: null, label: 'Черновик №7' }]),
    ),
    http.get('/api/tasks/:task/chats/:chat/proposal-choices', () =>
      HttpResponse.json(proposalChoicesFixture),
    ),
  );
  show();
  const message = await screen.findByRole('textbox', { name: 'Сообщение' });
  await userEvent.type(message, 'Вопрос о каталоге');
  const change = await screen.findByRole('button', { name: 'Предложить изменение' });
  await userEvent.click(change);
  await userEvent.type(
    await screen.findByRole('textbox', { name: 'Запрос изменения' }),
    'Добавить проверку',
  );
  expect(screen.queryByRole('textbox', { name: 'Сообщение' })).not.toBeInTheDocument();
  expect(await screen.findByRole('button', { name: 'Получить предложение' })).toBeDisabled();
  expect(screen.getByText(/Выберите требование и представление/)).toBeVisible();
  const sketch = screen.getByRole('button', { name: 'Эскиз потоков данных' });
  await userEvent.click(sketch);
  const description = await screen.findByRole('textbox', { name: 'Что показать на эскизе' });
  await userEvent.clear(description);
  await userEvent.type(description, 'Только обмен');
  expect(screen.getAllByRole('textbox')).toHaveLength(1);
  await userEvent.click(change);
  expect(screen.getByRole('textbox', { name: 'Запрос изменения' })).toHaveValue(
    'Добавить проверку',
  );
  await userEvent.click(sketch);
  expect(screen.getByRole('textbox', { name: 'Что показать на эскизе' })).toHaveValue(
    'Только обмен',
  );
  await userEvent.click(screen.getByRole('button', { name: 'Вернуться к сообщению' }));
  expect(screen.getByRole('textbox', { name: 'Сообщение' })).toHaveValue('Вопрос о каталоге');
  await userEvent.click(screen.getByRole('button', { name: 'Скрыть контекст' }));
  expect(screen.queryByRole('group', { name: 'Действия с моделью' })).not.toBeInTheDocument();
});

it('restores persisted sketch cards from the chat index after a new page load', async () => {
  const sketch = { ...sketchFixture, chat_id: fixtureId('a') };
  let detailReads = 0;
  snapshot = {
    ...empty,
    messages: [
      {
        id: sketch.message_id,
        role: 'assistant',
        content: 'Сохранённый эскиз',
        position: 1,
        incomplete: false,
      },
    ],
  };
  server.use(
    http.get('/api/tasks/:task/chats/:chat/sketches', () => HttpResponse.json([sketch])),
    http.get('/api/tasks/:task/sketches/:sketch', () => {
      detailReads += 1;
      return HttpResponse.json(sketch);
    }),
  );
  const first = show();
  expect(
    await screen.findByRole('figure', { name: `Эскиз: ${sketch.graph.title} · вариант 1` }),
  ).toBeVisible();
  expect(screen.getByRole('button', { name: 'Изменить эскиз' })).toBeVisible();
  expect(screen.getByRole('button', { name: 'Учесть эскиз в предложении' })).toBeVisible();
  first.unmount();
  snapshot = { ...snapshot, chat: { ...snapshot.chat, state: 'closed', state_revision: 1 } };
  show();
  expect(
    await screen.findByRole('figure', { name: `Эскиз: ${sketch.graph.title} · вариант 1` }),
  ).toBeVisible();
  expect(screen.getByText('Эскиз для обсуждения', { exact: true })).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Изменить эскиз' })).not.toBeInTheDocument();
  expect(
    screen.queryByRole('button', { name: 'Учесть эскиз в предложении' }),
  ).not.toBeInTheDocument();
  expect(detailReads).toBe(0);
});

it('shows a returned sketch while an earlier empty history request is still pending', async () => {
  const sketch = { ...sketchFixture, chat_id: fixtureId('a') };
  let releaseInitial = () => {};
  const initialResponse = new Promise<void>((resolve) => {
    releaseInitial = resolve;
  });
  let reads = 0;
  server.use(
    http.get('/api/tasks/:task/chats/:chat/sketches', async () => {
      reads += 1;
      if (reads === 1) {
        await initialResponse;
        return HttpResponse.json([]);
      }
      return HttpResponse.json([sketch]);
    }),
    http.get('/api/tasks/:task/diagram-sources', () =>
      HttpResponse.json([{ source: sketch.source, created_at: null, label: 'Черновик №7' }]),
    ),
    http.post('/api/tasks/:task/chats/:chat/sketches', () => {
      snapshot = {
        ...empty,
        messages: [
          {
            id: sketch.message_id,
            role: 'assistant',
            content: 'Сохранённый эскиз после повтора',
            position: 1,
            incomplete: false,
          },
        ],
      };
      return HttpResponse.json(sketch);
    }),
  );
  show();
  try {
    await waitFor(() => expect(reads).toBe(1));
    const tools = await screen.findByRole('group', { name: 'Действия с моделью' });
    expect(
      within(screen.getByRole('region', { name: 'Контекст задачи' })).getByRole('group', {
        name: 'Действия с моделью',
      }),
    ).toBe(tools);
    await userEvent.click(within(tools).getByRole('button', { name: 'Эскиз потоков данных' }));
    expect(await screen.findByRole('combobox', { name: 'Редакция для эскиза' })).toHaveDisplayValue(
      'Черновик №7',
    );
    await userEvent.selectOptions(
      await screen.findByRole('combobox', { name: 'Редакция для эскиза' }),
      await screen.findByRole('option', { name: 'Черновик №7' }),
    );
    await userEvent.type(
      screen.getByRole('textbox', { name: 'Что показать на эскизе' }),
      'Покажи сохранённый поток.',
    );
    await userEvent.click(screen.getByRole('button', { name: 'Подготовить эскиз' }));
    expect(
      await screen.findByRole('figure', { name: `Эскиз: ${sketch.graph.title} · вариант 1` }),
    ).toBeVisible();
    expect(screen.queryByText('Сохранённый эскиз после повтора')).not.toBeInTheDocument();
  } finally {
    releaseInitial();
  }
});

it('labels a saved source check independently of the configured model', async () => {
  const run = acceptQuestion();
  snapshot = { ...snapshot, runs: [{ ...run, source_check: true }] };
  show();
  const answer = await screen.findByRole('article', { name: 'Ответ ассистента' });
  expect(within(answer).getByText('Без вызова модели')).toBeVisible();
  expect(within(answer).queryByText(run.model)).not.toBeInTheDocument();
});

it('keeps historical model labels per answer and marks an unrecorded model honestly', async () => {
  const first = acceptQuestion();
  snapshot = {
    ...snapshot,
    messages: [
      ...snapshot.messages,
      {
        id: fixtureId('second-model'),
        role: 'assistant',
        content: 'Другой ответ',
        position: 3,
        incomplete: false,
      },
      {
        id: fixtureId('legacy-model'),
        role: 'assistant',
        content: 'Старый ответ без run',
        position: 4,
        incomplete: false,
      },
    ],
    runs: [
      { ...first, model: 'historical/model-a' },
      {
        ...first,
        id: fixtureId('run-b'),
        assistant_message_id: fixtureId('second-model'),
        model: 'historical/model-b',
      },
    ],
  };
  show();
  const answers = await screen.findAllByRole('article', { name: 'Ответ ассистента' });
  expect(within(answers[0]!).getByText('historical/model-a')).toBeVisible();
  expect(within(answers[1]!).getByText('historical/model-b')).toBeVisible();
  expect(within(answers[2]!).getByText('Модель не записана')).toBeVisible();
});

it('identifies a saved architecture proposal without claiming its model was unrecorded', async () => {
  const id = proposalFixture.message_id;
  snapshot = {
    ...empty,
    messages: [
      {
        id,
        role: 'assistant',
        content: proposalFixture.request_text,
        position: 1,
        incomplete: false,
      },
    ],
  };
  server.use(
    http.get('/api/tasks/:task/chats/:chat/proposals', () => HttpResponse.json([id])),
    http.get('/api/tasks/:task/proposals/:proposal', () =>
      HttpResponse.json({ ...proposalFixture, model_profile: 'historical/proposal-model' }),
    ),
    http.get('/api/tasks/:task/proposals/:proposal/status', () =>
      HttpResponse.json(proposalProgressFixture()),
    ),
  );

  show();

  expect(await screen.findByText('Предложение архитектуры')).toBeVisible();
  expect(screen.queryByRole('article', { name: 'Ответ ассистента' })).not.toBeInTheDocument();
  expect(screen.queryByText('Модель не записана')).not.toBeInTheDocument();
});

it('renders message tables while preserving pipes in code and evidence links', async () => {
  const user = userEvent.setup();
  const copy = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue();
  const content =
    '| Требование | Срок |\n| --- | --- |\n| R-02 | 06:15 UTC |\n| Пример кода | `a \\| b` |\n\n`left | right`\n\n```sh\nprintf data | sort\n```\n\nобычный текст | с разделителем\n\n[Источник](/documents?version=source)\n\n[Небезопасная ссылка](javascript:alert%281%29)';
  snapshot = {
    ...empty,
    messages: [
      { id: fixtureId('table-user'), role: 'user', content, position: 1, incomplete: false },
      { id: fixtureId('table-answer'), role: 'assistant', content, position: 2, incomplete: false },
    ],
  };

  show();

  const tables = await screen.findAllByRole('table');
  expect(tables).toHaveLength(2);
  for (const table of tables) {
    expect(within(table).getByRole('columnheader', { name: 'Требование' })).toBeVisible();
    expect(within(table).getByRole('cell', { name: 'R-02' })).toBeVisible();
    expect(within(table).getByRole('cell', { name: '06:15 UTC' })).toBeVisible();
  }
  expect(screen.getAllByText('left | right', { selector: 'code' })).toHaveLength(2);
  expect(screen.getAllByText('a | b', { selector: 'code' })).toHaveLength(2);
  expect(screen.getAllByText('printf data | sort', { selector: 'code' })).toHaveLength(2);
  expect(screen.getAllByText('обычный текст | с разделителем')).toHaveLength(2);
  for (const link of screen.getAllByRole('link', { name: 'Источник' }))
    expect(link).toHaveAttribute('href', '/documents?version=source');
  for (const link of screen.getAllByText('Небезопасная ссылка', { selector: 'a' }))
    expect(link).not.toHaveAttribute('href', expect.stringMatching(/^javascript:/u));
  await user.click(screen.getAllByRole('button', { name: 'Скопировать исходный текст' })[0]!);
  expect(copy).toHaveBeenCalledWith(content);
  expect(screen.getByRole('button', { name: 'Исходный текст скопирован' })).toBeVisible();
  copy.mockRestore();
});

it('renders pasted BRD rows for both roles without changing quoted, escaped or coded content', async () => {
  const user = userEvent.setup();
  const copy = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue();
  const content = [
    '| R-02 | Получать справочник |',
    '',
    '| Система продаж | Публикует события | Kafka |',
    '| Система подразделений | Предоставляет справочник | HTTP/443 |',
    '',
    '> | ARCH-02 | Использовать [защищённый источник](/documents?version=source), [небезопасный источник](javascript:alert%281%29) и ``a | b`` |',
    '',
    '| Формат | `a \\| b` |',
    '| Сравнение | **A и B** |',
    '',
    'A | B',
    '',
    '| A | B |',
    '',
    '| Несовпадающая | ширина |',
    '| Система | Обязанности | HTTP/443 |',
    '',
    '\\| R-03 \\| Буквальная строка \\|',
    '',
    '`| R-04 | Код без изменений |`',
    '',
    '```plantuml',
    '| R-05 | Код в блоке |',
    '@startuml',
    'A | B',
    '@enduml',
    '```',
  ].join('\n');
  snapshot = {
    ...empty,
    messages: [
      { id: fixtureId('source-user'), role: 'user', content, position: 1, incomplete: false },
      {
        id: fixtureId('source-answer'),
        role: 'assistant',
        content,
        position: 2,
        incomplete: false,
      },
    ],
  };

  show();

  const tables = await screen.findAllByRole('table');
  expect(tables).toHaveLength(8);
  expect(screen.queryAllByRole('columnheader')).toHaveLength(0);
  expect(screen.getAllByRole('cell', { name: 'R-02' })).toHaveLength(2);
  expect(screen.getAllByRole('cell', { name: 'Получать справочник' })).toHaveLength(2);
  expect(screen.getAllByRole('cell', { name: 'HTTP/443' })).toHaveLength(2);
  expect(screen.getAllByText('a | b', { selector: 'code' })).toHaveLength(2);
  expect(screen.getAllByText('a \\| b', { selector: 'code' })).toHaveLength(2);
  expect(screen.getAllByText('A и B', { selector: 'strong' })).toHaveLength(2);
  expect(screen.getAllByText('A | B', { selector: 'p' })).toHaveLength(2);
  expect(screen.getAllByText('| A | B |', { selector: 'p' })).toHaveLength(2);
  expect(screen.getAllByText(/Несовпадающая \| ширина/u, { selector: 'p' })).toHaveLength(2);
  expect(screen.getAllByText('| R-03 | Буквальная строка |', { selector: 'p' })).toHaveLength(2);
  expect(screen.getAllByText('| R-04 | Код без изменений |', { selector: 'code' })).toHaveLength(2);
  expect(
    screen.getAllByText('| R-05 | Код в блоке |', { exact: false, selector: 'code' }),
  ).toHaveLength(2);
  const quotes = screen.getAllByRole('blockquote');
  expect(quotes).toHaveLength(2);
  for (const quote of quotes) {
    const link = within(quote).getByRole('link', { name: 'защищённый источник' });
    expect(link).toHaveAttribute('href', '/documents?version=source');
  }
  for (const link of screen.getAllByText('небезопасный источник', { selector: 'a' }))
    expect(link).not.toHaveAttribute('href', expect.stringMatching(/^javascript:/u));
  const buttons = screen.getAllByRole('button', { name: 'Скопировать исходный текст' });
  for (const button of buttons) await user.click(button);
  expect(copy).toHaveBeenNthCalledWith(1, content);
  expect(copy).toHaveBeenNthCalledWith(2, content);
  copy.mockRestore();
});

it('recovers an uncertain finish after remount and resumes the same saved conversation', async () => {
  acceptQuestion();
  const commands: unknown[] = [];
  let lost = true;
  server.use(
    http.post('/api/chats/:id/state', async ({ request }) => {
      const command: unknown = await request.json();
      commands.push(command);
      if (lost) {
        lost = false;
        snapshot = { ...snapshot, chat: { ...snapshot.chat, state: 'closed', state_revision: 1 } };
        return HttpResponse.error();
      }
      return HttpResponse.json({ chat_id: empty.chat.id, state: 'closed', state_revision: 1 });
    }),
  );
  const first = show();
  await userEvent.click(await screen.findByRole('button', { name: 'Завершить тему' }));
  expect(await screen.findByText('Тема завершена')).toBeVisible();
  expect(screen.queryByRole('textbox', { name: 'Сообщение' })).not.toBeInTheDocument();
  first.unmount();
  show();
  await userEvent.click(
    await screen.findByRole('button', { name: 'Проверить и повторить команду' }),
  );
  expect(commands).toHaveLength(2);
  expect(commands[1]).toEqual(commands[0]);
  server.use(
    http.post('/api/chats/:id/state', () => {
      snapshot = { ...snapshot, chat: { ...snapshot.chat, state: 'open', state_revision: 2 } };
      return HttpResponse.json({ chat_id: empty.chat.id, state: 'open', state_revision: 2 });
    }),
  );
  await userEvent.click(await screen.findByRole('button', { name: 'Возобновить тему' }));
  expect(await screen.findByRole('textbox', { name: 'Сообщение' })).toBeVisible();
  expect(screen.getByText('Сохранённый ответ')).toBeVisible();
  expect(screen.getByText('Вопрос', { exact: true })).toBeVisible();
});

it('reconstructs proposal cards by message ID while preserving similar ordinary text and composer drafts', async () => {
  const id = proposalFixture.message_id;
  snapshot = {
    ...empty,
    messages: [
      {
        id,
        role: 'assistant',
        content: 'Изменённая служебная подпись',
        position: 1,
        incomplete: false,
      },
      {
        id: fixtureId('ordinary-proposal'),
        role: 'assistant',
        content: 'Предложение изменения: обычный ответ',
        position: 2,
        incomplete: false,
      },
    ],
  };
  server.use(
    http.get('/api/tasks/:task/chats/:chat/proposals', () => HttpResponse.json([id])),
    http.get('/api/tasks/:task/proposals/:proposal', () => HttpResponse.json(proposalFixture)),
    http.get('/api/tasks/:task/proposals/:proposal/status', () =>
      HttpResponse.json(proposalProgressFixture()),
    ),
  );
  const first = show();
  expect(await screen.findByRole('heading', { name: proposalFixture.request_text })).toBeVisible();
  const history = screen.getByRole('region', { name: 'История сообщений' });
  expect(
    within(history).getByRole('heading', { name: 'История сообщений', level: 2 }),
  ).toBeInTheDocument();
  expect(
    within(history).getByRole('heading', { name: proposalFixture.request_text, level: 3 }),
  ).toBeVisible();
  expect(screen.queryByText('Изменённая служебная подпись')).not.toBeInTheDocument();
  expect(screen.getByText('Предложение изменения: обычный ответ')).toBeVisible();
  await userEvent.type(screen.getByRole('textbox', { name: 'Сообщение' }), 'Обычный черновик');
  first.unmount();
  const reopened = show();
  expect(await screen.findByRole('heading', { name: proposalFixture.request_text })).toBeVisible();
  expect(screen.getByRole('textbox', { name: 'Сообщение' })).toHaveValue('Обычный черновик');
  server.use(
    http.get('/api/tasks/:task/chats/:chat/proposals', () =>
      HttpResponse.json({ code: 'unavailable' }, { status: 503 }),
    ),
  );
  await reopened.client.invalidateQueries({
    queryKey: [...scopeKey, 'proposal-messages', empty.chat.task_id, empty.chat.id],
  });
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Не удалось открыть сохранённые предложения',
  );
  expect(screen.getByRole('heading', { name: proposalFixture.request_text })).toBeVisible();
  expect(screen.getByRole('textbox', { name: 'Сообщение' })).toHaveValue('Обычный черновик');
});
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
it('lets keyboard users focus the scrollable conversation history', async () => {
  show();
  const history = await screen.findByRole('region', { name: 'История сообщений' });
  expect(history).toHaveAttribute('tabindex', '0');
  history.focus();
  expect(history).toHaveFocus();
});

it('leaves the empty layout after the first message without losing the reply or keyboard history', async () => {
  server.use(
    http.post(`/api/chats/${fixtureId('a')}/runs`, () => HttpResponse.json(acceptQuestion())),
  );
  show();
  const history = await screen.findByRole('region', { name: 'История сообщений' });
  const input = screen.getByRole('textbox', { name: 'Сообщение' });
  await userEvent.type(input, 'Вопрос');
  await userEvent.click(screen.getByRole('button', { name: 'Отправить сообщение' }));

  expect(await screen.findByText('Сохранённый ответ')).toBeVisible();
  expect(screen.getByText('Вопрос', { exact: true })).toBeVisible();
  expect(input).toHaveValue('');
  history.focus();
  expect(history).toHaveFocus();
});
afterEach(() => {
  vi.restoreAllMocks();
  server.resetHandlers();
  snapshot = empty;
  sessionStore.clear();
});

it('keeps the conversation and composer visible after a background history error', async () => {
  acceptQuestion();
  const { client } = show();
  await screen.findByText('Сохранённый ответ');
  const input = screen.getByRole('textbox', { name: 'Сообщение' });
  await userEvent.type(input, 'Черновик');
  server.use(
    http.get(`/api/chats/${fixtureId('a')}`, () => new HttpResponse(null, { status: 503 })),
  );
  await client.invalidateQueries({ queryKey: [...scopeKey, 'chat', fixtureId('a')] });
  expect(await screen.findByRole('alert')).toHaveTextContent('Не удалось обновить историю');
  expect(screen.getByText('Сохранённый ответ')).toBeVisible();
  expect(input).toHaveValue('Черновик');
});

it.each(['getItem', 'setItem', 'removeItem'] as const)(
  'sends and reopens drafts when session storage %s throws',
  async (method) => {
    vi.spyOn(Storage.prototype, method).mockImplementation(() => {
      throw new Error('Storage denied');
    });
    server.use(
      http.post(`/api/chats/${fixtureId('a')}/runs`, () => HttpResponse.json(acceptQuestion())),
    );
    const view = show();
    const input = await screen.findByRole('textbox', { name: 'Сообщение' });
    await userEvent.type(input, 'Вопрос');
    view.unmount();
    const reopened = show();
    expect(await screen.findByRole('textbox', { name: 'Сообщение' })).toHaveValue('Вопрос');
    await userEvent.click(screen.getByRole('button', { name: 'Отправить сообщение' }));
    expect(await screen.findByText('Сохранённый ответ')).toBeVisible();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    reopened.unmount();
  },
);
afterAll(() => server.close());
function show(path = '/') {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const view = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Chat chatId={fixtureId('a')} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { client, ...view };
}

it('focuses the exact saved message opened from a decision', async () => {
  acceptQuestion();
  show(`/chats/${fixtureId('a')}#message-${fixtureId('answer')}`);
  const message = await screen.findByRole('article', { name: 'Ответ ассистента' });
  expect(message).toHaveAttribute('id', `message-${fixtureId('answer')}`);
  expect(message).toHaveFocus();
});

it('disables sending until the draft contains text', async () => {
  show();
  const input = await screen.findByRole('textbox', { name: 'Сообщение' });
  const send = screen.getByRole('button', { name: 'Отправить сообщение' });
  expect(send).toBeDisabled();
  await userEvent.type(input, '   ');
  expect(send).toBeDisabled();
  await userEvent.type(input, 'Вопрос');
  expect(send).toBeEnabled();
  await userEvent.clear(input);
  expect(send).toBeDisabled();
});

it('preserves unsent input when server history is refreshed', async () => {
  const { client } = show();
  const input = await screen.findByRole('textbox', { name: 'Сообщение' });
  await userEvent.type(input, 'Несохранённый вопрос');
  await client.invalidateQueries({ queryKey: [...scopeKey, 'chat', fixtureId('a')] });
  expect(input).toHaveValue('Несохранённый вопрос');
});

it('restores the draft when a chat is reopened', async () => {
  sessionStorage.setItem(`draft:${fixtureId('a')}`, 'Сохранённый черновик');
  show();
  expect(await screen.findByRole('textbox', { name: 'Сообщение' })).toHaveValue(
    'Сохранённый черновик',
  );
});

it.each(['unchanged', 'before retry', 'during retry'])(
  'retries the same command and preserves a draft edited %s',
  async (edit) => {
    const saved = { command_id: crypto.randomUUID(), content: 'Вопрос' };
    sessionStorage.setItem(`pending:${fixtureId('a')}`, JSON.stringify(saved));
    const commands: unknown[] = [];
    let confirm = () => {};
    const confirmation = new Promise<void>((resolve) => {
      confirm = resolve;
    });
    server.use(
      http.post(`/api/chats/${fixtureId('a')}/runs`, async ({ request }) => {
        const command: unknown = await request.json();
        commands.push(command);
        if (commands.length === 1) return HttpResponse.error();
        if (edit === 'during retry') await confirmation;
        return HttpResponse.json(acceptQuestion());
      }),
    );
    show();
    await userEvent.type(await screen.findByRole('textbox', { name: 'Сообщение' }), 'Вопрос');
    await userEvent.click(screen.getByRole('button', { name: 'Отправить сообщение' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Не удалось');
    const input = screen.getByRole('textbox', { name: 'Сообщение' });
    if (edit === 'before retry') {
      await userEvent.clear(input);
      await userEvent.type(input, 'Новый вопрос');
    }
    await userEvent.click(screen.getByRole('button', { name: 'Повторить отправку' }));
    if (edit === 'during retry') {
      await userEvent.clear(input);
      await userEvent.type(input, 'Новый вопрос');
      await userEvent.keyboard('{Enter}');
      expect(commands).toHaveLength(2);
      confirm();
    }
    await waitFor(() => expect(screen.getByText('Сохранённый ответ')).toBeVisible());
    expect(commands).toHaveLength(2);
    expect(commands[0]).toEqual(saved);
    expect(commands[0]).toEqual(commands[1]);
    const expectedDraft = edit === 'unchanged' ? '' : 'Новый вопрос';
    await waitFor(() => expect(input).toHaveValue(expectedDraft));
    expect(sessionStorage.getItem(`draft:${fixtureId('a')}`) ?? '').toBe(expectedDraft);
    expect(screen.getAllByText('Вопрос', { exact: true })).toHaveLength(1);
  },
);

it('keeps cancellation attached to its answer after a later completed run', async () => {
  const runs: Snapshot['runs'] = [
    {
      config_digest: 'test-config',
      created_at: '2026-01-01T00:00:00Z',

      id: fixtureId('cancelled'),
      chat_id: fixtureId('a'),
      assistant_message_id: fixtureId('partial'),
      status: 'cancelled',
      sequence: 3,
      content: 'Неполный список рисков',
      incomplete: true,
      error_code: null,
      model: 'fake-chat',
      source_check: false,
    },
    {
      config_digest: 'test-config',
      created_at: '2026-01-01T00:00:00Z',

      id: fixtureId('completed'),
      chat_id: fixtureId('a'),
      assistant_message_id: fixtureId('complete'),
      status: 'completed',
      sequence: 8,
      content: 'Полный ответ',
      incomplete: false,
      error_code: null,
      model: 'fake-chat',
      source_check: false,
    },
  ];
  snapshot = {
    ...empty,
    messages: runs.map((run, index) => ({
      id: run.assistant_message_id,
      role: 'assistant',
      content: run.content,
      position: index + 1,
      incomplete: run.incomplete,
    })),
    runs,
  };
  show();
  await screen.findByText('Неполный список рисков');
  const answers = screen.getAllByRole('article', { name: 'Ответ ассистента' });
  expect(within(answers[0]!).getByRole('status')).toHaveTextContent('Генерация отменена');
  expect(within(answers[1]!).getByRole('status')).toHaveTextContent('Ответ завершён');
});

it.each(['Я', '😀'])('accepts exactly 16000 Unicode characters (%s)', async (character) => {
  show();
  const input = await screen.findByRole('textbox', { name: 'Сообщение' });
  fireEvent.change(input, { target: { value: character.repeat(16000) } });
  expect(screen.getByRole('button', { name: 'Отправить сообщение' })).toBeEnabled();
  expect(input).toHaveAttribute('aria-invalid', 'false');
});

it('keeps oversized input and explains the limit before sending', async () => {
  let requests = 0;
  server.use(
    http.post(`/api/chats/${fixtureId('a')}/runs`, () => {
      requests++;
      return HttpResponse.json({}, { status: 422 });
    }),
  );
  show();
  const input = await screen.findByRole('textbox', { name: 'Сообщение' });
  const text = 'Я'.repeat(16001);
  fireEvent.change(input, { target: { value: text } });
  await userEvent.keyboard('{Enter}');
  expect(screen.getByRole('button', { name: 'Отправить сообщение' })).toBeDisabled();
  expect(screen.getByRole('alert')).toHaveTextContent('16 000');
  expect(input).toHaveValue(text);
  expect(sessionStorage.getItem(`draft:${fixtureId('a')}`)).toBe(text);
  expect(requests).toBe(0);
});

it('explains server validation without losing the question', async () => {
  server.use(
    http.post(`/api/chats/${fixtureId('a')}/runs`, () =>
      HttpResponse.json(
        {
          detail: [
            { loc: ['body', 'content'], type: 'string_too_long', ctx: { max_length: 16000 } },
          ],
        },
        { status: 422 },
      ),
    ),
  );
  show();
  const input = await screen.findByRole('textbox', { name: 'Сообщение' });
  await userEvent.type(input, 'Сохранить мой вопрос');
  await userEvent.click(screen.getByRole('button', { name: 'Отправить сообщение' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('16 000');
  expect(input).toHaveValue('Сохранить мой вопрос');
  expect(sessionStorage.getItem(`draft:${fixtureId('a')}`)).toBe('Сохранить мой вопрос');
});

it.each(['unchanged', 'edited'])(
  'acknowledges a retry after leaving the chat, preserving only an %s draft',
  async (edit) => {
    let count = 0;
    let confirm = () => {};
    const confirmation = new Promise<void>((resolve) => {
      confirm = resolve;
    });
    server.use(
      http.post(`/api/chats/${fixtureId('a')}/runs`, async () => {
        if (++count === 1) return HttpResponse.error();
        await confirmation;
        return HttpResponse.json(acceptQuestion());
      }),
    );
    const view = show();
    const input = await screen.findByRole('textbox', { name: 'Сообщение' });
    await userEvent.type(input, 'Вопрос');
    await userEvent.click(screen.getByRole('button', { name: 'Отправить сообщение' }));
    await screen.findByRole('alert');
    if (edit === 'edited') {
      await userEvent.clear(input);
      await userEvent.type(input, 'Новый черновик');
    }
    await userEvent.click(screen.getByRole('button', { name: 'Повторить отправку' }));
    await waitFor(() => expect(count).toBe(2));
    view.unmount();
    confirm();
    await waitFor(() => expect(sessionStorage.getItem(`pending:${fixtureId('a')}`)).toBeNull());
    show();
    expect(await screen.findByRole('textbox', { name: 'Сообщение' })).toHaveValue(
      edit === 'edited' ? 'Новый черновик' : '',
    );
    expect(snapshot.runs).toHaveLength(1);
  },
);

it('explains a saved diagram index failure and lets the architect retry', async () => {
  snapshot = {
    ...empty,
    messages: [
      {
        id: fixtureId('diagram'),
        role: 'assistant',
        content: 'Сохранённый вид архитектуры',
        position: 1,
        incomplete: false,
      },
    ],
  };
  server.use(
    http.get('/api/tasks/:task/chats/:chat/diagrams', () =>
      HttpResponse.json({ code: 'database_unavailable' }, { status: 503 }),
    ),
  );
  show();
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Не удалось открыть сохранённые схемы',
  );
  expect(screen.getByText('Сохранённый вид архитектуры')).toBeVisible();
  server.use(http.get('/api/tasks/:task/chats/:chat/diagrams', () => HttpResponse.json([])));
  await userEvent.click(screen.getByRole('button', { name: 'Повторить загрузку схем' }));
  await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument());
  expect(screen.getByText('Сохранённый вид архитектуры')).toBeVisible();
});

it.each(['Изменённая подпись', 'Проекция модели: Исторический вид · Черновик №1'])(
  'replaces indexed diagram text %s while retaining similar ordinary text',
  async (caption) => {
    const diagramId = fixtureId('saved-diagram');
    snapshot = {
      ...empty,
      messages: [
        {
          id: diagramId,
          role: 'assistant',
          content: caption,
          position: 1,
          incomplete: false,
        },
        {
          id: fixtureId('ordinary'),
          role: 'assistant',
          content: 'Проекция модели: обычный ответ',
          position: 2,
          incomplete: false,
        },
      ],
    };
    server.use(
      http.get('/api/tasks/:task/chats/:chat/diagrams', () => HttpResponse.json([diagramId])),
      http.get('/api/tasks/:task/diagrams/:message', ({ params }) => {
        expect(params['message']).toBe(diagramId);
        return HttpResponse.json({
          message_id: diagramId,
          task_id: empty.chat.task_id,
          source: { kind: 'draft', version: 1, digest: 'a'.repeat(64) },
          revision_label: 'Черновик №1',
          model_digest: 'a'.repeat(64),
          svg_digest: 'b'.repeat(64),
          projection: {
            view_id: fixtureId('view'),
            view_name: 'Исторический вид',
            profile: 'light-v1',
            puml: '@startuml\n@enduml\n',
            nodes: [],
            edges: [],
          },
        });
      }),
    );
    const view = show();
    expect(await screen.findByRole('heading', { name: 'Исторический вид' })).toBeVisible();
    expect(screen.getAllByRole('img', { name: /Схема «/ })).toHaveLength(1);
    expect(screen.getByText('Проекция модели: обычный ответ')).toBeVisible();
    expect(screen.queryByText(caption)).not.toBeInTheDocument();
    view.unmount();
    // A fresh QueryClient models history reconstruction without retained in-memory metadata.
    const reopened = show();
    expect(await screen.findByRole('heading', { name: 'Исторический вид' })).toBeVisible();
    expect(screen.queryByText(caption)).not.toBeInTheDocument();
    server.use(
      http.get(
        '/api/tasks/:task/chats/:chat/diagrams',
        () => new HttpResponse(null, { status: 503 }),
      ),
    );
    await reopened.client.invalidateQueries({
      queryKey: [...scopeKey, 'diagram-messages', empty.chat.task_id, empty.chat.id],
    });
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Не удалось открыть сохранённые схемы',
    );
    expect(screen.getByRole('heading', { name: 'Исторический вид' })).toBeVisible();
    expect(screen.queryByText(caption)).not.toBeInTheDocument();
    expect(screen.getByText('Проекция модели: обычный ответ')).toBeVisible();
    server.use(
      http.get('/api/tasks/:task/chats/:chat/diagrams', () => HttpResponse.json([diagramId])),
    );
    await userEvent.click(screen.getByRole('button', { name: 'Повторить загрузку схем' }));
    await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument());
  },
);

it('keeps the review link to the referenced analysis visible in a reopened answer', async () => {
  const path = '/requirements?run=' + fixtureId('extraction');
  snapshot = {
    ...empty,
    messages: [
      {
        id: fixtureId('answer'),
        role: 'assistant',
        position: 1,
        incomplete: false,
        content:
          '«ссылка не подтверждена»\n\n> **Проверьте ссылки на требования.** ' +
          '[Сверить требования](' +
          path +
          ')',
      },
    ],
  };
  show();
  const answer = await screen.findByRole('article', { name: 'Ответ ассистента' });
  const review = await within(answer).findByRole('link', { name: 'Сверить требования' });
  expect(review).toHaveAttribute('href', path);
  expect(within(answer).getByText('Проверьте ссылки на требования.')).toBeVisible();
});
