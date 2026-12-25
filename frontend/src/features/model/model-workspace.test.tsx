import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { configure, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { delay, http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it, vi } from 'vitest';
import { ModelWorkspace } from './model-workspace';
import { TaskContext, createTaskScope } from '../../shared/api/scope/task-context';
import type { ModelView } from '../../shared/api/resources/diagrams';

const task = '10000000-0000-4000-8000-000000000002';
const loader = '755c8bdc-9f7f-56e2-8336-c56286d476a6';
const dataView = 'a52a3729-c766-5cdb-b6fe-b550dca6b807';
const callView = 'd111fe51-36c5-53b9-8ad1-06adbe3566ce';
const dataNode = '0f6f8d58-9983-529a-9d10-c40dc273588c';
const callNode = '77e36d54-ee08-5653-84a3-6764bda14b6d';
const source = { kind: 'draft' as const, version: 1, digest: 'a'.repeat(64) };
const svg =
  '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="400"><text x="20" y="40">Сервис загрузки данных</text></svg>';

function view(id: string): ModelView {
  return {
    requirements: [],
    source,
    revision_label: 'Черновик №1',
    model_digest: source.digest,
    svg,
    svg_digest: 'b'.repeat(64),
    projection: {
      view_id: id,
      view_name: id === dataView ? 'Потоки данных' : 'Взаимодействия',
      profile: 'light-v1',
      puml: '@startuml\ncomponent "Сервис загрузки данных"\n@enduml',
      nodes: [
        {
          marker: 'N1',
          instance_id: id === dataView ? dataNode : callNode,
          entity_id: loader,
          kind: 'component',
          name: 'Сервис загрузки данных',
          label: 'Сервис загрузки данных',
        },
      ],
      edges: [],
    },
    objects: [
      {
        object: {
          id: loader,
          name: 'Сервис загрузки данных',
          kind: 'component',
          alias: 'загрузчик',
          revision: 1,
          owner_id: null,
          platform_id: null,
          storage_id: null,
          attributes: [
            { name: 'назначение', value: 'Загружает продажи после готовности справочника' },
          ],
          provenance: {
            kind: 'manual',
            author: 'Архитектор',
            basis: ['R-02'],
            source_ids: [],
            requirement_refs: [],
            rule_refs: [],
            decision_refs: [],
            subject_refs: [],
          },
          quality: { status: 'needs_review', basis: 'Проверки не выполнены', check_ids: [] },
          approval: { status: 'not_requested', note: 'Не запрошено' },
        },
        usages: [
          {
            view_id: dataView,
            view_name: 'Потоки данных',
            instance_id: dataNode,
            label: 'Сервис загрузки данных',
          },
          {
            view_id: callView,
            view_name: 'Взаимодействия',
            instance_id: callNode,
            label: 'Сервис загрузки данных',
          },
        ],
      },
    ],
    references:
      id === dataView
        ? [
            {
              reference_id: callNode,
              view_id: callView,
              view_name: 'Взаимодействия',
              direction: 'include',
            },
          ]
        : [],
  };
}

const server = setupServer(
  http.post('/api/tasks/:task/model-interactions', () =>
    HttpResponse.json({
      task_id: task,
      source: source,
      revision_label: 'Черновик',
      model_digest: source.digest,
      systems: [],
      interfaces: [],
      interactions: [],
      sources: [],
      diagram: { nodes: [], edges: [], views: [] },
    }),
  ),
  http.get('/api/tasks/:task/diagram-sources', () =>
    HttpResponse.json([{ source, created_at: null, label: 'Черновик №1' }]),
  ),
  http.post('/api/tasks/:task/model-data', () =>
    HttpResponse.json({
      task_id: task,
      source,
      revision_label: 'Черновик №1',
      model_digest: source.digest,
      data_sets: [],
      flows: [],
      diagram: { nodes: [], edges: [], views: [] },
      sources: [],
    }),
  ),
  http.post('/api/tasks/:task/diagram-views', () =>
    HttpResponse.json({
      views: [
        { id: dataView, name: 'Потоки данных' },
        { id: callView, name: 'Взаимодействия' },
      ],
    }),
  ),
  http.post('/api/tasks/:task/model-view', async ({ request }) => {
    const body = (await request.json()) as { view_id: string; source: unknown };
    expect(body.source).toEqual(source);
    return HttpResponse.json(view(body.view_id));
  }),
);

beforeAll(() => {
  configure({ asyncUtilTimeout: 10000 });
  server.listen({ onUnhandledFrame: 'error' });
  Object.defineProperty(HTMLDialogElement.prototype, 'showModal', {
    configurable: true,
    value: function (this: HTMLDialogElement) {
      this.setAttribute('open', '');
    },
  });
  Object.defineProperty(HTMLDialogElement.prototype, 'close', {
    configurable: true,
    value: function (this: HTMLDialogElement) {
      this.removeAttribute('open');
      fireEvent(this, new Event('close'));
    },
  });
});
afterEach(() => server.resetHandlers());
afterAll(() => {
  server.close();
  configure({ asyncUtilTimeout: 1000 });
  vi.restoreAllMocks();
});

function mount(
  path = '/model',
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
) {
  render(
    <QueryClientProvider client={client}>
      <TaskContext value={createTaskScope(task)}>
        <MemoryRouter initialEntries={[path]}>
          <ModelWorkspace />
        </MemoryRouter>
      </TaskContext>
    </QueryClientProvider>,
  );
}

it('shows shared object properties and navigates occurrences and Include in the same pinned revision', async () => {
  mount();
  const selected = await screen.findByRole('region', { name: 'Потоки данных' });
  expect(within(selected).queryByRole('heading', { name: 'Потоки данных' })).toBeVisible();
  expect(within(selected).getByRole('img', { name: 'Потоки данных' })).toBeVisible();
  expect(
    within(selected).getByRole('heading', { name: 'Объекты вида (1)', level: 2 }),
  ).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Сервис загрузки данных' }));
  const dialog = screen.getByRole('dialog', { name: 'Сервис загрузки данных' });
  expect(within(dialog).getByText(loader)).not.toBeVisible();
  await userEvent.click(within(dialog).getByText('Технические сведения объекта'));
  expect(within(dialog).getByText(loader)).toBeVisible();
  expect(within(dialog).getByText('Загружает продажи после готовности справочника')).toBeVisible();
  const usages = within(dialog).getAllByText('Вхождение в виде');
  await userEvent.click(usages[0]!);
  await userEvent.click(usages[1]!);
  expect(within(dialog).getByText(dataNode)).toBeVisible();
  expect(within(dialog).getByText(callNode)).toBeVisible();
  await userEvent.click(within(dialog).getByRole('button', { name: 'Взаимодействия' }));
  await screen.findByRole('region', { name: 'Взаимодействия' });
  expect(screen.getByRole('dialog', { name: 'Сервис загрузки данных' })).toHaveTextContent(loader);
  await userEvent.click(screen.getByRole('button', { name: 'Закрыть свойства' }));
  await userEvent.click(screen.getByRole('button', { name: /^Потоки данных/ }));
  await userEvent.click(await screen.findByRole('button', { name: 'Содержит → Взаимодействия' }));
  await screen.findByRole('region', { name: 'Взаимодействия' });
}, 20000);

it('supports keyboard and modifier wheel zoom, reset, source copy and snapshot downloads', async () => {
  const user = userEvent.setup();
  mount();
  await screen.findByRole('region', { name: 'Потоки данных' });
  const canvas = screen.getByRole('region', { name: 'Прокрутка увеличенной схемы' });
  canvas.focus();
  await user.keyboard('+');
  expect(screen.getByRole('status', { name: 'Текущий масштаб' })).toHaveTextContent('125%');
  fireEvent.wheel(canvas, { deltaY: -100, ctrlKey: true });
  expect(screen.getByRole('status', { name: 'Текущий масштаб' })).toHaveTextContent('150%');
  fireEvent.wheel(canvas, { deltaY: 100, metaKey: true });
  expect(screen.getByRole('status', { name: 'Текущий масштаб' })).toHaveTextContent('125%');
  fireEvent.wheel(canvas, { deltaY: 100 });
  expect(screen.getByRole('status', { name: 'Текущий масштаб' })).toHaveTextContent('125%');
  await user.keyboard('0');
  expect(screen.getByRole('status', { name: 'Текущий масштаб' })).toHaveTextContent('100%');
  await user.click(screen.getByRole('button', { name: 'Код PlantUML' }));
  await user.click(screen.getByRole('button', { name: 'Копировать PlantUML' }));
  expect(await navigator.clipboard.readText()).toBe(view(dataView).projection.puml);
  await user.click(screen.getByRole('button', { name: 'Вернуться к схеме' }));
  expect(screen.getByRole('link', { name: 'Скачать SVG' })).toHaveAttribute(
    'href',
    `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`,
  );
  expect(screen.getByRole('link', { name: 'Скачать .puml' })).toHaveAttribute(
    'href',
    `data:text/plain;charset=utf-8,${encodeURIComponent(view(dataView).projection.puml)}`,
  );
}, 20000);

it.each(['invalid', ''])(
  'explains invalid pin %j without substituting the current model',
  async (pin) => {
    mount(`/model?snapshot=${pin}`);
    expect(await screen.findByRole('alert')).toHaveTextContent('Некорректная ссылка');
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
  },
);

it('shows the saved revision in the same local time as the proposal', async () => {
  const created = '2026-12-25T22:04:54Z';
  server.use(
    http.get('/api/tasks/:task/diagram-sources', () =>
      HttpResponse.json([
        {
          source: { kind: 'draft', version: 2, digest: 'c'.repeat(64) },
          created_at: null,
          label: 'Черновик №2',
        },
        { source, label: 'Черновик №1', created_at: created },
      ]),
    ),
  );
  mount('/model?draft=1');
  const label = 'Черновик №1 · ' + new Date(created).toLocaleString('ru-RU');
  expect(await screen.findByRole('combobox', { name: 'Редакция' })).toHaveDisplayValue(label);
});

it('resolves the overview draft number to its immutable digest instead of the latest snapshot', async () => {
  server.use(
    http.get('/api/tasks/:task/diagram-sources', () =>
      HttpResponse.json([
        {
          source: { kind: 'draft', version: 2, digest: 'c'.repeat(64) },
          created_at: null,
          label: 'Черновик №2',
        },
        { source, created_at: null, label: 'Черновик №1' },
      ]),
    ),
  );
  mount(`/model?draft=1&view=${callView}`);
  await screen.findByRole('region', { name: 'Взаимодействия' });
  expect(screen.getByRole('combobox', { name: 'Редакция' })).toHaveDisplayValue('Черновик №1');
  await userEvent.click(screen.getByText('Диагностика для разработчика'));
  expect(screen.getByText('Черновик №1', { selector: 'p' })).toBeVisible();
});

it('refuses an unavailable overview revision instead of opening the latest model', async () => {
  mount('/model?draft=99');
  expect(await screen.findByRole('alert')).toHaveTextContent('снимок недоступен');
  expect(screen.queryByRole('img')).not.toBeInTheDocument();
});

it('waits for refreshed revisions before auto-pinning a cached old default after acceptance', async () => {
  const latest = { kind: 'draft' as const, version: 2, digest: 'c'.repeat(64) };
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(
    [...createTaskScope(task).key, 'diagram-sources'],
    [{ source, created_at: null, label: 'Черновик №1' }],
  );
  server.use(
    http.get('/api/tasks/:task/diagram-sources', async () => {
      await delay(20);
      return HttpResponse.json([
        { source: latest, created_at: null, label: 'Черновик №2' },
        { source, created_at: null, label: 'Черновик №1' },
      ]);
    }),
    http.post('/api/tasks/:task/model-view', () =>
      HttpResponse.json({
        ...view(dataView),
        source: latest,
        revision_label: 'Черновик №2',
        model_digest: latest.digest,
      }),
    ),
  );
  mount('/model', client);
  await waitFor(
    () =>
      expect(screen.getByRole('combobox', { name: 'Редакция' })).toHaveDisplayValue('Черновик №2'),
    { timeout: 1000 },
  );
});

it('shows the first-model entry path when no snapshots exist', async () => {
  server.use(http.get('/api/tasks/:task/diagram-sources', () => HttpResponse.json([])));
  mount();
  expect(await screen.findByRole('heading', { name: 'Модель пока не подготовлена' })).toBeVisible();
  expect(screen.getByRole('link', { name: 'Открыть предложения' })).toHaveAttribute(
    'href',
    `/tasks/${task}/proposals`,
  );
});

it('shows renderer failure and retries the same pin', async () => {
  let calls = 0;
  server.use(
    http.post('/api/tasks/:task/model-view', () => {
      calls += 1;
      return HttpResponse.json(
        { code: 'diagram_renderer_unavailable', message: 'PlantUML' },
        { status: 503 },
      );
    }),
  );
  mount();
  expect(await screen.findByRole('alert')).toHaveTextContent('PlantUML недоступен');
  await userEvent.click(screen.getByRole('button', { name: 'Повторить' }));
  expect(calls).toBe(2);
  expect(screen.queryByRole('img')).not.toBeInTheDocument();
});

it('offers a first-view action when an available revision has no views', async () => {
  server.use(http.post('/api/tasks/:task/diagram-views', () => HttpResponse.json({ views: [] })));
  mount();
  expect(await screen.findByText(/В этой редакции нет представлений/)).toBeVisible();
  expect(screen.getByRole('link', { name: 'Открыть предложения' })).toHaveAttribute(
    'href',
    `/tasks/${task}/proposals`,
  );
  expect(screen.queryByRole('img')).not.toBeInTheDocument();
});

it('restores the exact canvas position when the browser shifts it while help is open', async () => {
  mount();
  await screen.findByRole('region', { name: 'Потоки данных' });
  const canvas = screen.getByRole('region', { name: 'Прокрутка увеличенной схемы' });
  Object.defineProperty(canvas, 'scrollTo', {
    value: (options: ScrollToOptions) =>
      Object.assign(canvas, { scrollLeft: options.left, scrollTop: options.top }),
  });
  Object.assign(canvas, { scrollLeft: 85, scrollTop: 120 });
  const scale = screen.getByRole('combobox', { name: 'Масштаб схемы' });
  fireEvent.change(scale, { target: { value: '150' } });
  const help = screen.getByRole('button', { name: 'Как читать схему' });
  await userEvent.click(help);
  Object.assign(canvas, { scrollLeft: 86, scrollTop: 121 });
  await userEvent.click(screen.getByRole('button', { name: 'Вернуться к схеме' }));
  expect(canvas.scrollLeft).toBe(85);
  expect(canvas.scrollTop).toBe(120);
  expect(scale).toHaveValue('150');
  expect(help).toHaveFocus();
});

it.each<{
  kinds: ModelView['projection']['edges'][number]['kind'][];
  explanation: string;
}>([
  { kinds: [], explanation: 'В этом представлении связи не показаны.' },
  {
    kinds: ['association'],
    explanation:
      'Ассоциации показывают связи между объектами и сами по себе не означают вызов или передачу данных.',
  },
  {
    kinds: ['data_flow'],
    explanation: 'Стрелки потоков показывают направление передачи данных: источник → получатель.',
  },
  {
    kinds: ['association', 'data_flow'],
    explanation: 'Стрелки потоков показывают направление передачи данных: источник → получатель.',
  },
  {
    kinds: ['association', 'interaction'],
    explanation: 'Стрелки вызовов показывают направление вызова: инициатор → получатель.',
  },
])(
  'explains actual relationship kinds $kinds in an arbitrary view',
  async ({ kinds, explanation }) => {
    const modelView = view(dataView);
    modelView.projection.view_name = 'Архитектурное представление';
    modelView.projection.edges = kinds.map((kind, index) => ({
      kind,
      entity_id: `20000000-0000-4000-8000-00000000000${index}`,
      instance_id: `30000000-0000-4000-8000-00000000000${index}`,
      marker: `E${index + 1}`,
      name: 'Связь объектов',
      label: 'Связь объектов',
      source_id: loader,
      target_id: loader,
      source_node_id: dataNode,
      target_node_id: dataNode,
    }));
    server.use(http.post('/api/tasks/:task/model-view', () => HttpResponse.json(modelView)));
    mount('/model?section=data');
    await userEvent.click(await screen.findByRole('button', { name: 'Как читать схему' }));
    const help = within(screen.getByRole('dialog', { name: 'Как читать схему' }));
    expect(help.getByText(explanation, { exact: false })).toBeVisible();
    expect(
      help.queryByText(/^Стрелки показывают направление передачи данных/),
    ).not.toBeInTheDocument();
  },
);
