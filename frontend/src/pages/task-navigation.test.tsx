import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import type { ProjectSummary, TaskSummary, TaskOverview } from '../shared/api/generated/types.gen';
import { fixtureId } from '../shared/api/test-network-fixtures';
import { ThemeProvider } from '../shared/ui/theme-provider';
import { sessionStore } from '../shared/ui/session-storage';
import { WorkspaceRoute } from './workspace-route';

const a = fixtureId('task-navigation-a');
const b = fixtureId('task-navigation-b');
const p = fixtureId('task-navigation-project');
const q = fixtureId('task-navigation-other-project');
function task(id: string, projectId: string, title: string): TaskSummary {
  return {
    title,
    binding: {
      task_id: id,
      project_id: projectId,
      workspace_id: fixtureId('workspace'),
      repository_id: fixtureId('repository'),
      branch_ref: `refs/heads/task/${id}`,
      base_main_sha: null,
      head_sha: null,
      git_state: 'ready',
    },
  };
}
const taskA = task(a, p, 'Анализ отчётности');
const taskB = task(b, q, 'Сверка каталога');
const initialProjects: ProjectSummary[] = [
  {
    project_id: p,
    workspace_id: fixtureId('workspace'),
    title: 'Отчётность',
    can_create_tasks: true,
  },
  {
    project_id: q,
    workspace_id: fixtureId('workspace'),
    title: 'Каталог',
    can_create_tasks: false,
  },
];
let projects = initialProjects;
let tasks = [taskA, taskB];
function overview(id: string): TaskOverview {
  const current = tasks.find((item) => item.binding.task_id === id) ?? taskA;
  return {
    project: {
      id: current.binding.project_id,
      title:
        projects.find((item) => item.project_id === current.binding.project_id)?.title ??
        'Отчётность',
    },
    task: { id, title: current.title },
    documents_count: 0,
    analyses: { items: [], has_more: false },
    selected_analysis: null,
    architecture: null,
    questions: [],
    metrics: [],
    next_action: {
      kind: 'upload_documents',
      href: '/documents',
      question_id: null,
      question: null,
    },
    links: {
      analysis: null,
      architecture: '/#overview-architecture',
      documents: '/documents',
      questions: '/requirements?tab=clarifications',
    },
  };
}
const server = setupServer(
  http.get('/api/projects', () => HttpResponse.json(projects)),
  http.get('/api/projects/:id/tasks', ({ params }) =>
    HttpResponse.json(tasks.filter((item) => item.binding.project_id === params.id)),
  ),
  http.get('/api/tasks/:id', ({ params }) => {
    const selected = tasks.find((item) => item.binding.task_id === params.id);
    return selected
      ? HttpResponse.json(selected.binding)
      : HttpResponse.json({ code: 'not_found' }, { status: 404 });
  }),
  http.get('/api/tasks/:id/overview', ({ params }) =>
    HttpResponse.json(overview(String(params.id))),
  ),
  http.get('/api/tasks/:id/documents', ({ params }) =>
    HttpResponse.json([
      {
        file_id: fixtureId(`file-${String(params.id)}`),
        task_id: params.id,
        name: params.id === a ? 'BRD отчётности.md' : 'BRD каталога.md',
        created_at: '2026-12-09T00:00:00Z',
        latest_version: null,
      },
    ]),
  ),
  http.get('/api/tasks/:task/documents/:id/versions', () => HttpResponse.json([])),
  http.get('/api/tasks/:id/extractions/history', () =>
    HttpResponse.json({ items: [], has_more: false }),
  ),
  http.get('/api/tasks/:id/chats', () => HttpResponse.json([])),
  http.get('/api/model', () => HttpResponse.json({ model: 'fake-chat', available: true })),
  http.get('/api/preferences', () => HttpResponse.json({ theme: 'system' })),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterAll(() => server.close());
afterEach(() => {
  server.resetHandlers();
  projects = initialProjects;
  tasks = [taskA, taskB];
  sessionStore.clear();
});
function Location() {
  const location = useLocation();
  const navigate = useNavigate();
  return (
    <>
      <output aria-label="Адрес">
        {location.pathname}
        {location.search}
      </output>
      <button onClick={() => void navigate(-1)}>Назад</button>
    </>
  );
}
function show(path = `/tasks/${a}`) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <ThemeProvider>
        <MemoryRouter initialEntries={[path]}>
          <Location />
          <Routes>
            <Route path="/" element={<WorkspaceRoute />} />
            <Route path="/tasks/:taskId" element={<WorkspaceRoute />} />
            <Route path="/tasks/:taskId/documents" element={<WorkspaceRoute />} />
            <Route path="/tasks/:taskId/requirements" element={<WorkspaceRoute />} />
          </Routes>
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  );
  return client;
}
async function openPicker() {
  await screen.findByRole('heading', { name: taskA.title });
  await userEvent.click(screen.getByRole('button', { name: /^Выбрать проект и задачу:/ }));
  return screen.getByRole('dialog', { name: 'Проект и задача' });
}

it('selects a real project and task, opens its overview, and restores the prior task with Back', async () => {
  show();
  const picker = await openPicker();
  await userEvent.click(
    within(picker).getByRole('button', { name: 'Каталог Выбрать задачу проекта' }),
  );
  expect(within(picker).queryByRole('button', { name: 'Новая задача' })).not.toBeInTheDocument();
  await userEvent.click(within(picker).getByRole('button', { name: taskB.title }));
  expect(await screen.findByRole('heading', { name: taskB.title })).toBeVisible();
  expect(screen.getByLabelText('Адрес')).toHaveTextContent(`/tasks/${b}`);
  expect(screen.getByRole('link', { name: 'Документы' })).toHaveAttribute(
    'href',
    `/tasks/${b}/documents`,
  );
  await userEvent.click(screen.getByRole('button', { name: 'Назад' }));
  expect(await screen.findByRole('heading', { name: taskA.title })).toBeVisible();
});

it('opens and closes the picker by keyboard and restores focus to its trigger', async () => {
  show();
  await screen.findByRole('heading', { name: taskA.title });
  const trigger = screen.getByRole('button', { name: /^Выбрать проект и задачу:/ });
  expect(trigger).toHaveAccessibleName(/Текущий проект.*Отчётность.*Анализ отчётности/);
  trigger.focus();
  await userEvent.keyboard('{Enter}');
  const picker = screen.getByRole('dialog', { name: 'Проект и задача' });
  expect(within(picker).getByRole('button', { name: 'Отчётность Текущий проект' })).toHaveFocus();
  await userEvent.keyboard('{Escape}');
  expect(screen.queryByRole('dialog', { name: 'Проект и задача' })).not.toBeInTheDocument();
  expect(trigger).toHaveFocus();
});

it('keeps document analysis drafts with their original task after switching and returning', async () => {
  show(`/tasks/${a}/documents`);
  expect(await screen.findByRole('heading', { name: 'BRD отчётности.md' })).toBeVisible();
  await userEvent.click(screen.getByText('Уточнить анализ'));
  await userEvent.type(
    screen.getByRole('textbox', { name: 'На что обратить внимание (необязательно)' }),
    'Срок хранения в A',
  );
  await userEvent.click(screen.getByRole('button', { name: /^Выбрать проект и задачу:/ }));
  await userEvent.click(screen.getByRole('button', { name: 'Каталог Выбрать задачу проекта' }));
  await userEvent.click(screen.getByRole('button', { name: taskB.title }));
  await screen.findByRole('heading', { name: taskB.title });
  await userEvent.click(screen.getByRole('link', { name: 'Документы' }));
  expect(await screen.findByRole('heading', { name: 'BRD каталога.md' })).toBeVisible();
  await userEvent.click(screen.getByText('Уточнить анализ'));
  expect(
    screen.getByRole('textbox', { name: 'На что обратить внимание (необязательно)' }),
  ).toHaveValue('');
  await userEvent.type(
    screen.getByRole('textbox', { name: 'На что обратить внимание (необязательно)' }),
    'Только каталог B',
  );
  await userEvent.click(screen.getByRole('button', { name: 'Назад' }));
  await userEvent.click(screen.getByRole('button', { name: 'Назад' }));
  await screen.findByRole('heading', { name: 'BRD отчётности.md' });
  await userEvent.click(screen.getByText('Уточнить анализ'));
  expect(
    screen.getByRole('textbox', { name: 'На что обратить внимание (необязательно)' }),
  ).toHaveValue('Срок хранения в A');
  expect(screen.queryByText('BRD каталога.md')).not.toBeInTheDocument();
});

it('automatically opens the only available task and preserves its explicit URL', async () => {
  projects = [initialProjects[1]!];
  tasks = [taskB];
  show('/');
  expect(await screen.findByRole('heading', { name: taskB.title })).toBeVisible();
  expect(screen.getByLabelText('Адрес')).toHaveTextContent(`/tasks/${b}`);
});

it('shows unavailable tasks without loading their documents and lets the user choose an allowed task', async () => {
  show(`/tasks/${fixtureId('unavailable-task')}/documents`);
  expect(await screen.findByRole('heading', { name: 'Задача недоступна' })).toBeVisible();
  expect(screen.queryByRole('heading', { name: 'Документы' })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: /^Выбрать проект и задачу:/ }));
  await userEvent.click(await screen.findByRole('button', { name: taskA.title }));
  expect(await screen.findByRole('heading', { name: taskA.title })).toBeVisible();
});

it('shows the absence of allowed projects and tasks without a create action', async () => {
  projects = [];
  tasks = [];
  show('/');
  expect(await screen.findByRole('heading', { name: 'Нет доступных задач' })).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: /^Выбрать проект и задачу:/ }));
  expect(screen.getByText('Доступных проектов пока нет.')).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Новая задача' })).not.toBeInTheDocument();
});

it('retries an unavailable project list', async () => {
  let available = false;
  server.use(
    http.get('/api/projects', () =>
      available ? HttpResponse.json(projects) : new HttpResponse(null, { status: 503 }),
    ),
  );
  show();
  await openPicker();
  expect(await screen.findByRole('alert')).toHaveTextContent('Не удалось загрузить проекты.');
  available = true;
  await userEvent.click(screen.getByRole('button', { name: 'Повторить' }));
  expect(await screen.findByRole('button', { name: taskA.title })).toBeVisible();
});

it('retries task creation with the original command and opens the created overview', async () => {
  const commands: unknown[] = [];
  const created = task(fixtureId('created-task'), p, 'Новая архитектура');
  server.use(
    http.post('/api/projects/:id/tasks', async ({ request }) => {
      const command: unknown = await request.json();
      commands.push(command);
      if (commands.length === 1) return new HttpResponse(null, { status: 503 });
      tasks = [...tasks, created];
      return HttpResponse.json(created.binding, { status: 201 });
    }),
  );
  show();
  await openPicker();
  await userEvent.click(screen.getByRole('button', { name: 'Новая задача' }));
  await userEvent.type(screen.getByRole('textbox', { name: 'Название задачи' }), created.title);
  await userEvent.click(screen.getByRole('button', { name: 'Создать задачу' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Не удалось создать задачу.');
  expect(screen.getByRole('textbox', { name: 'Название задачи' })).toHaveAttribute('readonly');
  await userEvent.click(screen.getByRole('button', { name: 'Повторить создание' }));
  expect(await screen.findByRole('heading', { name: created.title })).toBeVisible();
  expect(commands).toHaveLength(2);
  expect(commands[1]).toEqual(commands[0]);
});

it('keeps the current location when a creation receipt arrives after the popup was dismissed', async () => {
  let release = () => {};
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  const created = task(fixtureId('late-created-task'), p, 'Поздняя задача');
  server.use(
    http.post('/api/projects/:id/tasks', async () => {
      await pending;
      tasks = [...tasks, created];
      return HttpResponse.json(created.binding, { status: 201 });
    }),
  );
  show();
  await openPicker();
  await userEvent.click(screen.getByRole('button', { name: 'Новая задача' }));
  await userEvent.type(screen.getByRole('textbox', { name: 'Название задачи' }), created.title);
  await userEvent.click(screen.getByRole('button', { name: 'Создать задачу' }));
  await userEvent.keyboard('{Escape}');
  await act(async () => {
    release();
    await pending;
  });
  await waitFor(() => expect(sessionStore.get(`create-task:${p}`)).toBeNull());
  expect(screen.getByLabelText('Адрес')).toHaveTextContent(`/tasks/${a}`);
  await userEvent.click(screen.getByRole('button', { name: /^Выбрать проект и задачу:/ }));
  expect(await screen.findByRole('button', { name: created.title })).toBeVisible();
});
