import { defaultTaskHandlers } from '../../shared/api/resources/task-test-fixtures';
import { fixtureId } from '../../shared/api/resources/test-network-fixtures';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { ThemeProvider } from '../../shared/ui/theme/theme-provider';
import { WorkspaceHeading } from './workspace-heading';
import { WorkspaceRoutes } from './workspace-routes';

const savedChat = {
  id: fixtureId('saved'),
  task_id: fixtureId('task'),
  title: 'Обсуждение сервиса',
  created_at: '2026-11-26T00:00:00Z',
};
const server = setupServer(
  ...defaultTaskHandlers(),
  http.get('/api/chats', () => HttpResponse.json([savedChat])),
  http.get('/api/model/connection', () =>
    HttpResponse.json({
      model: 'fake-chat',
      endpoint: 'http://fake-llm:8000',
      config_digest: 'test-profile',
      mode: 'fake',
      structured_mode: 'native_json_schema',
    }),
  ),
  http.get('/api/preferences', () => HttpResponse.json({ theme: 'system' })),
);

beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));

it('shows the latest question with its own time and no copied assistant text', async () => {
  const question = {
    text: 'Как проверяется доступность каталога?',
    asked_at: '2026-12-24T12:36:00Z',
  };
  server.use(
    http.get('/api/chats', () => HttpResponse.json([{ ...savedChat, last_question: question }])),
  );
  showWorkspace();
  expect(await screen.findByText(question.text)).toBeVisible();
  expect(screen.getByText(/Последний вопрос/)).toHaveAttribute('datetime', question.asked_at);
  expect(screen.queryByText(/^Создана /)).not.toBeInTheDocument();
});
afterEach(() => {
  server.resetHandlers();
  localStorage.clear();
  document.documentElement.classList.remove('dark');
});
afterAll(() => server.close());

function showWorkspace(
  path = '/chats',
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
) {
  render(
    <QueryClientProvider client={client}>
      <ThemeProvider>
        <MemoryRouter initialEntries={[path]}>
          <WorkspaceRoutes />
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  );
}

it('shows loading states and saved chat navigation when the model is unavailable', async () => {
  let respond = () => {};
  const pending = new Promise<void>((resolve) => {
    respond = resolve;
  });
  server.use(
    http.get('/api/chats', async () => {
      await pending;
      return HttpResponse.json([savedChat]);
    }),
    http.get('/api/model/connection', async () => {
      await pending;
      return new HttpResponse(null, { status: 503 });
    }),
  );

  showWorkspace();

  expect(await screen.findByText('Загружаем чаты…')).toBeVisible();
  expect(screen.getByText('Загружаем профиль…')).toBeVisible();
  respond();
  expect(await screen.findByText('Профиль недоступен')).toBeVisible();
  expect(await screen.findByRole('link', { name: savedChat.title })).toBeVisible();
});

it('retries a failed chat list request from the discussions section', async () => {
  let available = false;
  server.use(
    http.get('/api/chats', () =>
      available ? HttpResponse.json([savedChat]) : new HttpResponse(null, { status: 503 }),
    ),
  );

  showWorkspace();

  const navigation = within(await screen.findByRole('navigation', { name: 'Чаты' }));
  expect(await navigation.findByRole('alert')).toHaveTextContent('Не удалось загрузить чаты.');
  available = true;
  await userEvent.click(navigation.getByRole('button', { name: 'Повторить' }));
  expect(await navigation.findByRole('link', { name: savedChat.title })).toBeVisible();
  expect(navigation.queryByRole('alert')).not.toBeInTheDocument();
});

it('keeps the current workspace available when creating a chat fails', async () => {
  server.use(http.post('/api/chats', () => new HttpResponse(null, { status: 503 })));

  showWorkspace();

  const saved = await screen.findByRole('link', { name: savedChat.title });
  const create = screen.getByRole('button', { name: 'Новый чат' });
  await userEvent.click(create);
  expect(await screen.findByRole('alert')).toHaveTextContent('Не удалось выполнить запрос.');
  expect(create).toBeEnabled();
  expect(saved).toBeVisible();
  expect(screen.getByRole('heading', { name: 'Обсуждения', level: 1 })).toBeVisible();
});

it('keeps the selected theme locally when the server cannot save it', async () => {
  server.use(http.put('/api/preferences', () => new HttpResponse(null, { status: 503 })));

  showWorkspace();

  const theme = screen.getByRole('combobox', { name: 'Тема' });
  await userEvent.selectOptions(theme, 'dark');
  expect(await screen.findByText(/Выбор сохранён на устройстве/)).toBeVisible();
  expect(theme).toHaveValue('dark');
  expect(document.documentElement).toHaveClass('dark');
  expect(localStorage.getItem('saa-theme')).toBe('dark');
});

it('exposes documents and requirements as independent workspace sections', () => {
  showWorkspace();

  expect(screen.getByRole('link', { name: 'Документы' })).toHaveAttribute('href', '/documents');
  expect(screen.getByRole('link', { name: 'Требования' })).toHaveAttribute('href', '/requirements');
});

it('preserves a typed manual name when a delayed menu toggle arrives before save', async () => {
  const manual = 'План интеграции';
  let current = savedChat;
  let submitted: unknown;
  server.use(
    http.get('/api/chats', () => HttpResponse.json([current])),
    http.patch('/api/chats/:id', async ({ request }) => {
      submitted = await request.json();
      current = { ...savedChat, title: manual };
      return HttpResponse.json(current);
    }),
  );
  showWorkspace();
  await userEvent.click(await screen.findByLabelText(`Действия чата: ${savedChat.title}`));
  const input = screen.getByRole('textbox', { name: 'Название чата' });
  await userEvent.clear(input);
  await userEvent.type(input, manual);
  fireEvent(
    screen.getByRole('group', { name: `Настройки чата: ${savedChat.title}` }),
    new Event('toggle'),
  );
  expect(input).toHaveValue(manual);
  await userEvent.click(screen.getByRole('button', { name: 'Сохранить название' }));
  expect(await screen.findByRole('link', { name: manual })).toBeVisible();
  expect(submitted).toEqual({ title: manual });
});

it('shows a readable coded chat title while keeping the exact title available for editing', async () => {
  const raw = '| R-02 | Срок загрузки справочника |';
  server.use(http.get('/api/chats', () => HttpResponse.json([{ ...savedChat, title: raw }])));

  showWorkspace();

  expect(
    await screen.findByRole('link', { name: 'R-02 · Срок загрузки справочника' }),
  ).toBeVisible();
  await userEvent.click(screen.getByLabelText('Действия чата: R-02 · Срок загрузки справочника'));
  expect(screen.getByRole('textbox', { name: 'Название чата' })).toHaveValue(raw);
});

it('cleans an incomplete source-row title without cutting a manually supplied discussion name', () => {
  const title = '| R-02 | Ежедневное получение полного справочника подразделений';

  render(<WorkspaceHeading section="chat" title={title} />);

  expect(
    screen.getByRole('heading', {
      name: 'R-02 · Ежедневное получение полного справочника подразделений',
    }),
  ).toHaveAttribute('title', 'R-02 · Ежедневное получение полного справочника подразделений');
});

it('makes naming optional and submits the supplied discussion title explicitly', async () => {
  let submitted: unknown;
  server.use(
    http.post('/api/chats', async ({ request }) => {
      submitted = await request.json();
      return HttpResponse.json({ ...savedChat, title: 'План загрузки справочника' });
    }),
  );
  showWorkspace();

  await userEvent.click(screen.getByRole('button', { name: 'Задать название' }));

  const input = screen.getByRole('textbox', { name: 'Название обсуждения' });
  expect(input).toHaveFocus();
  expect(screen.getByRole('button', { name: 'Новый чат' })).toBeEnabled();
  await userEvent.type(input, 'План загрузки справочника');
  await userEvent.click(screen.getByRole('button', { name: 'Начать обсуждение' }));
  await waitFor(() => expect(submitted).toEqual({ title: 'План загрузки справочника' }));
});

it('collapses the project menu without hiding discussion controls', async () => {
  showWorkspace();
  const toggle = screen.getByRole('button', { name: 'Свернуть боковое меню' });
  await userEvent.click(toggle);
  expect(toggle).toHaveAttribute('aria-expanded', 'false');
  expect(
    screen.queryByRole('navigation', { name: 'Рабочее пространство' }),
  ).not.toBeInTheDocument();
  expect(await screen.findByRole('link', { name: savedChat.title })).toBeVisible();
  expect(screen.getByRole('button', { name: 'Новый чат' })).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Развернуть боковое меню' }));
  expect(screen.getByRole('navigation', { name: 'Рабочее пространство' })).toBeVisible();
});

it('keeps the selected analysis in real overview section links', () => {
  const run = fixtureId('analysis');
  showWorkspace(`/chats?run=${run}`);
  expect(screen.getByRole('link', { name: 'Обзор проектирования' })).toHaveAttribute(
    'href',
    `/?run=${run}`,
  );
  expect(screen.getByRole('link', { name: 'Модель и схемы' })).toHaveAttribute(
    'href',
    `/model?run=${run}`,
  );
  expect(screen.getByRole('link', { name: 'Итоговые артефакты' })).toHaveAttribute(
    'href',
    `/artifacts?run=${run}`,
  );
  expect(screen.getByRole('link', { name: 'Требования' })).toHaveAttribute(
    'href',
    `/requirements?run=${run}`,
  );
});

it('shows only the current project in the header of a section with its own heading', () => {
  showWorkspace();
  const main = within(screen.getByRole('main'));
  expect(main.getByText('Локальный проект')).toBeVisible();
  expect(main.getAllByText('Обсуждения')).toHaveLength(1);
  expect(main.getByRole('heading', { name: 'Обсуждения', level: 1 })).toBeVisible();
});

it('opens settings with no tasks and returns to the empty workspace', async () => {
  server.use(http.get('/api/projects', () => HttpResponse.json([])));
  showWorkspace('/');
  expect(await screen.findByText('Нет доступных задач')).toBeVisible();
  const settings = screen.getByRole('link', { name: 'Настройки моделей' });
  await userEvent.click(settings);
  expect(await screen.findByRole('heading', { name: 'Настройки моделей' })).toBeVisible();
  expect(settings).toHaveAttribute('aria-current', 'page');
  expect(screen.getByRole('link', { name: 'Обзор проектирования' })).not.toHaveAttribute(
    'aria-current',
  );
  expect(
    await within(screen.getByRole('region', { name: 'Текущий профиль' })).findByText('fake-chat'),
  ).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Назад' }));
  expect(await screen.findByText('Нет доступных задач')).toBeVisible();
  expect(settings).toHaveFocus();
});

it('keeps settings open if the previous page finishes creating a chat', async () => {
  const client = new QueryClient();
  let release = () => {};
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  server.use(
    http.post('/api/chats', async () => {
      await pending;
      return HttpResponse.json(savedChat);
    }),
  );
  showWorkspace('/chats', client);
  await userEvent.click(await screen.findByRole('button', { name: 'Новый чат' }));
  await waitFor(() => expect(client.isMutating()).toBe(1));
  await userEvent.click(screen.getByRole('link', { name: 'Настройки моделей' }));
  release();
  await waitFor(() => expect(client.isMutating()).toBe(0));
  expect(screen.getByRole('heading', { name: 'Настройки моделей' })).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Назад' }));
  expect(await screen.findByRole('heading', { name: 'Обсуждения', level: 1 })).toBeVisible();
});
