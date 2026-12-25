import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { ArchitectureDialogue } from '../proposals';
import {
  proposalChoicesFixture,
  proposalFixture,
} from '../../shared/api/resources/proposal-test-fixtures';
import { Link, MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it, vi } from 'vitest';
import { createTaskScope, TaskContext } from '../../shared/api/scope/task-context';
import { fixtureId } from '../../shared/api/resources/test-network-fixtures';
import { sessionStore } from '../../shared/storage/session-storage';
import {
  dataModelView,
  dataSvg,
  dataViewId,
  firstFlowId,
  modelData,
  modelSource,
  referenceId,
  secondFlowId,
} from './model-data-test-fixtures';
import { ModelWorkspace } from './model-workspace';
import { modelInteractions } from './model-interaction-test-fixtures';

const observedSources: unknown[] = [];
const server = setupServer(
  http.post('/api/tasks/:task/model-interactions', () =>
    HttpResponse.json({
      task_id: modelData.task_id,
      source: modelSource,
      revision_label: 'Черновик',
      model_digest: modelSource.digest,
      systems: [],
      interfaces: [],
      interactions: [],
      sources: [],
      diagram: { nodes: [], edges: [], views: [] },
    }),
  ),
  http.get(
    '/api/tasks/:task/discussion-operations/:operation',
    () => new HttpResponse(null, { status: 404 }),
  ),
  http.get('/api/tasks/:task/diagram-sources', () =>
    HttpResponse.json([{ source: modelSource, created_at: null, label: 'Черновик №2' }]),
  ),
  http.post('/api/tasks/:task/diagram-views', () =>
    HttpResponse.json({ views: [{ id: dataViewId, name: 'Потоки данных' }] }),
  ),
  http.post('/api/tasks/:task/model-view', () => HttpResponse.json(dataModelView)),
  http.post('/api/tasks/:task/model-data', async ({ request }) => {
    observedSources.push(await request.json());
    return HttpResponse.json(modelData);
  }),
);

beforeAll(() => {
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
afterEach(() => {
  server.resetHandlers();
  for (const source of observedSources.splice(0)) expect(source).toEqual(modelSource);
  sessionStore.clear();
});
afterAll(() => {
  server.close();
  vi.restoreAllMocks();
});

function mount(tab: string) {
  const query = new URLSearchParams({
    snapshot: JSON.stringify(modelSource),
    view: dataViewId,
    tab,
  });
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <TaskContext value={createTaskScope(modelData.task_id)}>
        <MemoryRouter initialEntries={[`/model?${query.toString()}`]}>
          <Routes>
            <Route path="/model" element={<ModelWorkspace />} />
            <Route path="/tasks/:task/chats/:chat" element={<p>Обсуждение</p>} />
          </Routes>
          <Address />
        </MemoryRouter>
      </TaskContext>
    </QueryClientProvider>,
  );
}

it('shows model data properties and pinned sources with identifiers collapsed', async () => {
  mount('catalog');
  const catalog = await screen.findByRole('region', { name: 'Каталог наборов данных' });
  expect(within(catalog).getByText('Внутренние данные')).toBeVisible();
  expect(within(catalog).getByText('Без постоянного хранения')).toBeVisible();
  expect(within(catalog).getByText('До окончания загрузки')).toBeVisible();
  await userEvent.click(within(catalog).getByRole('button', { name: 'Справочник подразделений' }));
  const dialog = screen.getByRole('dialog', { name: 'Справочник подразделений' });
  expect(within(dialog).getByText('После готовности справочника')).toBeVisible();
  expect(
    within(dialog).getByText('Справочник передаётся ежедневно после готовности источника.'),
  ).toBeVisible();
  expect(within(dialog).getByText(`context:${'c'.repeat(64)}`)).not.toBeVisible();
  expect(within(dialog).getByText(`analysis:requirement:${referenceId}:2`)).not.toBeVisible();
  expect(
    within(dialog).getByRole('link', { name: 'Открыть источник · BRD · раздел I · версия 1' }),
  ).toHaveAttribute('href', `/tasks/${modelData.task_id}/documents?version=source-v1`);
  expect(within(dialog).getByText(`Предметный ID: ${referenceId}`)).not.toBeVisible();
  await userEvent.click(within(dialog).getByText('Технические сведения'));
  expect(within(dialog).getByText(`context:${'c'.repeat(64)}`)).toBeVisible();
  expect(within(dialog).getByText(`analysis:requirement:${referenceId}:2`)).toBeVisible();
  expect(within(dialog).getByText(`Предметный ID: ${referenceId}`)).toBeVisible();
});

it('opens the exact flow arrow from its matrix row while preserving source, endpoints and download', async () => {
  mount('matrix');
  const matrix = await screen.findByRole('region', { name: 'Матрица потоков данных' });
  const rows = within(matrix).getAllByRole('row');
  expect(rows).toHaveLength(3);
  expect(rows[1]).toHaveTextContent('Система учёта подразделенийСервис загрузки данных');
  expect(rows[1]).toHaveTextContent('Ежедневно в 06:00 UTC');
  expect(rows[2]).toHaveTextContent('По запросу архитектора');
  await userEvent.click(
    within(rows[2]!).getByRole('button', { name: 'На схеме: Получение истории изменений' }),
  );
  const selected = screen.getByRole('region', { name: 'Выбранный поток' });
  expect(selected).toHaveTextContent('Получение истории изменений');
  expect(selected).toHaveTextContent('Система учёта подразделений → Сервис загрузки данных');
  expect(selected).toHaveTextContent('Соответствующая стрелка выделена');
  const image = screen.getByRole('img', { name: 'Потоки данных' });
  const imageSource = decodeURIComponent(image.getAttribute('src')!.split(',')[1]!);
  expect(imageSource).toContain(`data-selected-flow="${secondFlowId}"`);
  expect(imageSource).not.toContain(`data-selected-flow="${firstFlowId}"`);
  expect(screen.getByRole('link', { name: 'Скачать SVG' })).toHaveAttribute(
    'href',
    `data:image/svg+xml;charset=utf-8,${encodeURIComponent(dataSvg)}`,
  );
});

it('explains an absent rendered arrow instead of falsely confirming selection', async () => {
  server.use(
    http.post('/api/tasks/:task/model-view', () =>
      HttpResponse.json({ ...dataModelView, svg: '<svg xmlns="http://www.w3.org/2000/svg" />' }),
    ),
  );
  mount('matrix');
  await userEvent.click(
    await screen.findByRole('button', { name: 'На схеме: Получение справочника' }),
  );
  expect(screen.getByRole('alert')).toHaveTextContent('Не удалось выделить стрелку');
  expect(screen.queryByText('Соответствующая стрелка выделена')).not.toBeInTheDocument();
});

it('does not substitute model data when the requested historical snapshot is unavailable', async () => {
  server.use(
    http.post('/api/tasks/:task/model-data', () =>
      HttpResponse.json({ code: 'not_found' }, { status: 404 }),
    ),
  );
  mount('matrix');
  expect(await screen.findByRole('alert')).toHaveTextContent('Редакция или чат недоступны');
  expect(screen.queryByRole('region', { name: 'Матрица потоков данных' })).not.toBeInTheDocument();
});

it('opens dataset properties before any flow or diagram occurrence exists', async () => {
  server.use(
    http.post('/api/tasks/:task/model-data', () =>
      HttpResponse.json({ ...modelData, flows: [], diagram: { nodes: [], edges: [], views: [] } }),
    ),
  );
  mount('catalog');
  const catalog = await screen.findByRole('region', { name: 'Каталог наборов данных' });
  expect(within(catalog).getByText('Внутренние данные')).toBeVisible();
  expect(within(catalog).getByText('Потоки не заданы')).toBeVisible();
  await userEvent.click(within(catalog).getByRole('button', { name: 'Справочник подразделений' }));
  expect(screen.getByRole('dialog', { name: 'Справочник подразделений' })).toHaveTextContent(
    'До окончания загрузки',
  );
});

it('lists unplaced data flows and explains that no diagram arrow is available', async () => {
  server.use(
    http.post('/api/tasks/:task/model-data', () =>
      HttpResponse.json({
        ...modelData,
        flows: modelData.flows.map((flow) => ({ ...flow, usages: [] })),
        diagram: { ...modelData.diagram, views: [] },
      }),
    ),
  );
  mount('matrix');
  const matrix = await screen.findByRole('region', { name: 'Матрица потоков данных' });
  expect(within(matrix).getAllByRole('row')).toHaveLength(3);
  expect(
    within(matrix).getByRole('button', { name: 'На схеме: Получение справочника' }),
  ).toBeDisabled();
  expect(within(matrix).getAllByText('Не включён в вид')).toHaveLength(2);
});

it('shows the call catalog and matrix while keeping the dataset catalog reachable', async () => {
  const callsId = fixtureId('calls-view');
  const callView = {
    ...dataModelView,
    projection: {
      ...dataModelView.projection,
      view_id: callsId,
      view_name: 'Взаимодействия',
      edges: [
        {
          ...dataModelView.projection.edges[0]!,
          kind: 'interaction',
          name: 'Запрос справочника',
          label: 'Запрос справочника',
        },
      ],
    },
  };
  server.use(
    http.post('/api/tasks/:task/model-interactions', () =>
      HttpResponse.json({
        ...modelInteractions,
        interactions: [modelInteractions.interactions[0]!],
      }),
    ),
    http.post('/api/tasks/:task/diagram-views', () =>
      HttpResponse.json({
        views: [
          { id: dataViewId, name: 'Потоки данных' },
          { id: callsId, name: 'Взаимодействия' },
        ],
      }),
    ),
    http.post('/api/tasks/:task/model-view', async ({ request }) => {
      const body = (await request.json()) as { view_id: string };
      return HttpResponse.json(body.view_id === callsId ? callView : dataModelView);
    }),
  );
  mount('matrix');
  await screen.findByRole('region', { name: 'Матрица потоков данных' });
  await userEvent.click(screen.getByRole('button', { name: /^Взаимодействия/ }));
  const matrix = await screen.findByRole('region', { name: 'Матрица вызовов' });
  expect(within(matrix).getAllByRole('row')).toHaveLength(2);
  expect(within(matrix).getByText('Запрос справочника')).toBeVisible();
  expect(screen.queryByRole('region', { name: 'Матрица потоков данных' })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Каталог объектов' }));
  expect(screen.getByRole('region', { name: 'Каталог систем и интерфейсов' })).toHaveTextContent(
    'Сервис загрузки данных',
  );
  expect(screen.queryByRole('region', { name: 'Каталог наборов данных' })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: /^Потоки данных/ }));
  expect(screen.getByRole('region', { name: 'Каталог наборов данных' })).toHaveTextContent(
    'Внутренние данные',
  );
});

it('starts a persisted discussion with the exact historical dataset source instead of the latest model', async () => {
  const commands: unknown[] = [];
  server.use(
    http.get('/api/tasks/:task/diagram-sources', () =>
      HttpResponse.json([
        {
          source: { kind: 'draft', version: 3, digest: 'd'.repeat(64) },
          created_at: null,
          label: 'Черновик №3',
        },
        { source: modelSource, created_at: null, label: 'Черновик №2' },
      ]),
    ),
    http.post('/api/tasks/:task/discussions', async ({ request }) => {
      commands.push(await request.json());
      return HttpResponse.json({
        id: '10000000-0000-4000-8000-000000000004',
        task_id: modelData.task_id,
        title: 'Обсуждение справочника',
        created_at: '2026-12-11T00:00:00Z',
      });
    }),
  );
  mount('catalog');
  const catalog = await screen.findByRole('region', { name: 'Каталог наборов данных' });
  await userEvent.click(within(catalog).getByRole('button', { name: 'Справочник подразделений' }));
  const dialog = screen.getByRole('dialog', { name: 'Справочник подразделений' });
  await userEvent.click(within(dialog).getByRole('button', { name: 'Обсудить' }));
  await waitFor(() =>
    expect(screen.getByLabelText('Адрес').textContent).toBe(
      `/tasks/${modelData.task_id}/chats/10000000-0000-4000-8000-000000000004`,
    ),
  );
  expect(screen.queryByRole('heading', { name: 'Модель и схемы' })).not.toBeInTheDocument();
  expect(commands).toHaveLength(1);
  expect(commands).toEqual([
    expect.objectContaining({
      subject: {
        kind: 'model_data',
        design_scope: 'data_flows',
        source: modelSource,
        subject_id: referenceId,
        view_id: dataViewId,
      },
    }),
  ]);
});

function Address() {
  const location = useLocation();
  return <output aria-label="Адрес">{location.pathname + location.search}</output>;
}
it.each(['stay', 'switch', 'leave'])(
  'respects navigation during the post-create refresh: %s',
  async (action) => {
    const scope = createTaskScope(modelData.task_id);
    const chat = {
      id: proposalFixture.chat_id,
      task_id: scope.taskId,
      created_at: proposalFixture.created_at,
      title: 'Обсуждение архитектуры',
      state: 'open',
    };
    const url = '/api/tasks/:task/chats';
    let creations = 0;
    let posted = false;
    let refreshing = false;
    let release!: () => void;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    server.use(
      http.get('/api/tasks/:task/chats/:chat/proposal-choices', () =>
        HttpResponse.json({
          ...proposalChoicesFixture,
          base_version: modelSource.version,
          base_digest: modelSource.digest,
          analysis_digest: 'c'.repeat(64),
        }),
      ),
      http.get(url, async () => {
        if (!posted) return HttpResponse.json([]);
        refreshing = true;
        await gate;
        return HttpResponse.json([chat]);
      }),
      http.get(url + '/:chat', () => HttpResponse.json({ chat, messages: [], runs: [] })),
      http.post(url, () => {
        creations++;
        posted = true;
        return HttpResponse.json(chat, { status: 201 });
      }),
    );
    const client = new QueryClient();
    render(
      <MemoryRouter initialEntries={['/model?talk=' + firstFlowId]}>
        <TaskContext value={scope}>
          <QueryClientProvider client={client}>
            <Routes>
              <Route
                path="/model"
                element={
                  <ArchitectureDialogue view={dataModelView} calls={false} selected={null} />
                }
              />
              <Route path="/away" element={<p>Обзор</p>} />
            </Routes>
            <Link to="/away">Выйти</Link>
            <Address />
          </QueryClientProvider>
        </TaskContext>
      </MemoryRouter>,
    );
    const user = userEvent.setup();
    const create = screen.getByRole('button', { name: 'Создать обсуждение проекта' });
    await user.click(create);
    await waitFor(() => expect(refreshing).toBe(true));
    expect(create).toBeDisabled();
    if (action === 'switch')
      await user.selectOptions(screen.getByLabelText('Предмет обсуждения'), secondFlowId);
    if (action === 'leave') await user.click(screen.getByText('Выйти'));
    release();
    await waitFor(() => expect(client.isMutating()).toBe(0));
    const address = screen.getByLabelText('Адрес');
    if (action === 'leave') {
      expect(address).toHaveTextContent('/away');
      return;
    }
    const stay = action === 'stay';
    // Mutation completion precedes the router transition and the refreshed options.
    expect(await screen.findByRole('option', { name: chat.title })).toBeInTheDocument();
    await waitFor(() =>
      expect(address.textContent).toBe(
        '/model?talk=' + (stay ? firstFlowId + '&discussion=' + chat.id : secondFlowId),
      ),
    );
    expect(screen.getByLabelText('Предмет обсуждения')).toHaveValue(
      stay ? firstFlowId : secondFlowId,
    );
    expect(screen.getByLabelText('Обсуждение проекта')).toHaveValue(stay ? chat.id : '');
    if (stay) {
      await user.click(create);
      await waitFor(() => expect(client.isMutating()).toBe(0));
      expect(creations).toBe(1);
      expect(screen.getByLabelText('Обсуждение проекта')).toHaveValue(chat.id);
    }
  },
);
