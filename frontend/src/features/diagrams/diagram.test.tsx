import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import type { DiagramSource, DiagramView } from '../../shared/api/resources/diagrams';
import { DiagramCard } from './diagram-card';
import { DiagramPicker } from './diagram-picker';

const source = { kind: 'draft', version: 1, digest: 'a'.repeat(64) };

it.each<{ source: DiagramSource; label: string; pin: string }>([
  {
    source: { kind: 'git', sha: 'c'.repeat(40) },
    label: 'Git-редакция',
    pin: 'c'.repeat(40),
  },
  {
    source: { kind: 'draft', version: 7, digest: 'd'.repeat(64) },
    label: 'Черновик №7',
    pin: 'd'.repeat(64),
  },
])(
  'keeps $label concise and preserves its exact provenance in details',
  async ({ source: pinSource, label, pin }) => {
    const id = '50000000-0000-4000-8000-000000000001';
    const diagram: DiagramView = {
      message_id: id,
      task_id: id,
      source: pinSource,
      revision_label: `Сохранённая техническая подпись ${pin}`,
      model_digest: 'a'.repeat(64),
      svg_digest: 'b'.repeat(64),
      projection: {
        view_id: id,
        view_name: 'Отчётность',
        profile: 'light-v1',
        puml: '@startuml\n@enduml\n',
        nodes: [],
        edges: [],
      },
    };
    server.use(http.get('/api/tasks/:task/diagrams/:message', () => HttpResponse.json(diagram)));
    render(
      <QueryClientProvider client={new QueryClient()}>
        <DiagramCard taskId="task" messageId="message" />
      </QueryClientProvider>,
    );
    await screen.findByRole('heading', { name: 'Отчётность' });
    expect(screen.getAllByText(label)[0]).toBeVisible();
    expect(screen.getByText(/Структура проверена/)).toBeVisible();
    expect(screen.queryByText('ПРОЕКЦИЯ ПРОВЕРЕННОГО СНИМКА')).not.toBeInTheDocument();
    expect(screen.queryByText(/^Согласовано/)).not.toBeInTheDocument();
    expect(screen.getByText(pin, { exact: false })).not.toBeVisible();
    const user = userEvent.setup();
    await user.click(screen.getByText('Диагностика для разработчика', { exact: true }));
    expect(screen.getByText(pin, { exact: false })).toBeVisible();
    expect(screen.getByText(`Вид: ${id}`)).toBeVisible();
    expect(screen.getByText(`SHA-256 модели: ${diagram.model_digest}`)).toBeVisible();
    expect(screen.getByText(`SHA-256 SVG: ${diagram.svg_digest}`)).toBeVisible();
    expect(screen.getByText(/Профиль: light-v1/)).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'Скопировать диагностику' }));
    const copied = await navigator.clipboard.readText();
    expect(copied).toContain(pin);
    expect(copied).toContain(diagram.svg_digest);
    expect(copied).not.toContain(diagram.projection.puml);
    expect(screen.getByRole('link', { name: 'Скачать .puml' })).toHaveAttribute(
      'href',
      `/api/tasks/${id}/diagrams/${id}/files/puml`,
    );
    expect(screen.getByRole('link', { name: 'Скачать SVG' })).toHaveAttribute(
      'href',
      `/api/tasks/${id}/diagrams/${id}/files/svg`,
    );
  },
);
const server = setupServer(
  http.post('/api/tasks/:task/model-view', () =>
    HttpResponse.json({
      source,
      revision_label: 'Черновик №1',
      model_digest: source.digest,
      svg: '<svg xmlns="http://www.w3.org/2000/svg"/>',
      svg_digest: 'b'.repeat(64),
      projection: {
        view_id: '50000000-0000-4000-8000-000000000006',
        view_name: 'Потоки данных отчётности',
        profile: 'light-v1',
        puml: '@startuml\n@enduml\n',
        nodes: [],
        edges: [],
      },
      objects: [],
      references: [],
    }),
  ),
  http.get('/api/tasks/:task/diagram-sources', () =>
    HttpResponse.json([{ source, created_at: null, label: 'Черновик №1 · сегодня' }]),
  ),
  http.post('/api/tasks/:task/diagram-views', () =>
    HttpResponse.json({
      views: [{ id: '50000000-0000-4000-8000-000000000006', name: 'Потоки данных отчётности' }],
    }),
  ),
  http.post('/api/tasks/:task/chats/:chat/diagrams', () =>
    HttpResponse.json(
      { code: 'diagram_renderer_unavailable', message: 'PlantUML недоступен' },
      { status: 503 },
    ),
  ),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

it('starts with the newest available draft even if the server lists old drafts first, and hides an empty view list', async () => {
  const newest = { ...source, version: 8, digest: 'f'.repeat(64) };
  server.use(
    http.get('/api/tasks/:task/diagram-sources', () =>
      HttpResponse.json([
        { source, created_at: null, label: 'Черновик №1' },
        { source: newest, created_at: null, label: 'Черновик №8' },
        { source: { kind: 'git', sha: 'a'.repeat(40) }, created_at: null, label: 'История' },
      ]),
    ),
    http.post('/api/tasks/:task/diagram-views', async ({ request }) =>
      HttpResponse.json({
        views: (await request.text()).includes(newest.digest)
          ? []
          : [{ id: '50000000-0000-4000-8000-000000000006', name: 'Старая схема' }],
      }),
    ),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <DiagramPicker taskId="task" chatId="chat" />
    </QueryClientProvider>,
  );
  await userEvent.click(screen.getByRole('button', { name: 'Выбрать схему' }));
  expect(await screen.findByText(/В этой редакции нет схем/)).toBeVisible();
  expect(screen.getByRole('combobox', { name: 'Редакция' })).toHaveDisplayValue('Черновик №8');
  expect(screen.queryByRole('combobox', { name: 'Представление' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Добавить в историю чата' })).not.toBeInTheDocument();
  await userEvent.selectOptions(
    screen.getByRole('combobox', { name: 'Редакция' }),
    screen.getByRole('option', { name: 'Черновик №1' }),
  );
  expect(await screen.findByRole('option', { name: 'Старая схема' })).toBeVisible();
});

it('selects named revisions and views without a run, and explains renderer failure', async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <DiagramPicker taskId="task" chatId="chat" />
    </QueryClientProvider>,
  );
  await userEvent.click(screen.getByRole('button', { name: 'Выбрать схему' }));
  expect(await screen.findByRole('option', { name: 'Черновик №1 · сегодня' })).toBeVisible();
  await userEvent.selectOptions(
    screen.getByRole('combobox', { name: 'Редакция' }),
    screen.getByRole('option', { name: 'Черновик №1 · сегодня' }),
  );
  const view = await screen.findByRole('combobox', { name: 'Представление' });
  expect(
    await within(view).findByRole('option', { name: 'Потоки данных отчётности' }),
  ).toBeVisible();
  expect(
    await screen.findByRole('img', { name: 'Миниатюра схемы «Потоки данных отчётности»' }),
  ).toBeVisible();
  expect(screen.getByText(/без запроса к ИИ/)).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Добавить в историю чата' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('PlantUML');
});

it('retains the chosen immutable source when a newer revision is inserted', async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <DiagramPicker taskId="task" chatId="chat" />
    </QueryClientProvider>,
  );
  await userEvent.click(screen.getByRole('button', { name: 'Выбрать схему' }));
  await userEvent.selectOptions(
    screen.getByRole('combobox', { name: 'Редакция' }),
    await screen.findByRole('option', { name: 'Черновик №1 · сегодня' }),
  );
  server.use(
    http.get('/api/tasks/:task/diagram-sources', () =>
      HttpResponse.json([
        {
          source: { kind: 'git', sha: 'b'.repeat(40) },
          created_at: null,
          label: 'Новая публикация',
        },
        { source, created_at: null, label: 'Черновик №1 · сегодня' },
      ]),
    ),
  );
  await userEvent.click(screen.getByRole('button', { name: 'Обновить редакции' }));
  await screen.findByRole('option', { name: 'Новая публикация' });
  expect(screen.getByRole('combobox', { name: 'Редакция' })).toHaveDisplayValue(
    'Черновик №1 · сегодня',
  );
});

it('renders model names literally and describes associations without claiming a call initiator', async () => {
  const id = '50000000-0000-4000-8000-000000000001';
  const title = '[Модель](https://external.example)';
  const node = {
    marker: 'N1',
    instance_id: id,
    entity_id: id,
    name: 'Компонент',
    label: 'Компонент',
    kind: 'component',
  };
  server.use(
    http.get('/api/tasks/:task/diagrams/:message', () =>
      HttpResponse.json({
        message_id: id,
        task_id: id,
        source,
        revision_label: 'Черновик №1',
        model_digest: 'a'.repeat(64),
        svg_digest: 'b'.repeat(64),
        projection: {
          view_id: id,
          view_name: title,
          profile: 'light-v1',
          puml: '@startuml\n@enduml\n',
          nodes: [node],
          edges: [
            {
              ...node,
              marker: 'E1',
              name: 'Общее отношение',
              label: 'Локальная подпись',
              kind: 'association',
              source_id: id,
              target_id: id,
              source_node_id: id,
              target_node_id: id,
            },
          ],
        },
      }),
    ),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <DiagramCard taskId="task" messageId="message" />
    </QueryClientProvider>,
  );
  expect(await screen.findByRole('heading', { name: title })).toBeVisible();
  expect(screen.queryByRole('link', { name: 'Модель' })).not.toBeInTheDocument();
  await userEvent.click(screen.getByText('Объекты и отношения (1 / 1)'));
  expect(screen.getByText('Компонент', { exact: true })).toBeVisible();
  expect(screen.getByText('Общее отношение', { exact: true })).toBeVisible();
  const identifiers = screen.getAllByText(id, { exact: true });
  expect(identifiers).toHaveLength(4);
  for (const identifier of identifiers) expect(identifier).not.toBeVisible();
  expect(screen.getByText('E1 · Общее отношение')).not.toBeVisible();
  await userEvent.click(screen.getByText('Диагностика для разработчика'));
  expect(screen.getByText('E1 · Общее отношение')).toBeVisible();
  for (const identifier of identifiers) expect(identifier).toBeVisible();
  expect(screen.queryByText(/^[NE]\d+:/)).not.toBeInTheDocument();
  expect(screen.getByText(/Связь объектов/)).toBeVisible();
  expect(screen.getByText(/Локальная подпись/)).toBeVisible();
  expect(screen.queryByText(/Инициатор/)).not.toBeInTheDocument();
});
