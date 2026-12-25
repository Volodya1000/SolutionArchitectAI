import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it, vi } from 'vitest';
import { TaskContext, createTaskScope } from '../../shared/api/scope/task-context';
import { sessionStore } from '../../shared/storage/session-storage';
import { dialogueSchema } from '../../shared/api/resources/proposals';
import {
  proposalChoicesFixture,
  proposalReceiptFixture,
} from '../../shared/api/resources/proposal-test-fixtures';
import { ModelWorkspace } from './model-workspace';
import {
  dataModelView,
  dataViewId,
  firstFlowId,
  modelData,
  modelSource,
} from './model-data-test-fixtures';
import {
  interactionId,
  interactionModelView,
  interactionSvg,
  interactionViewId,
  interfaceId,
  linkedModelData,
  modelInteractions,
  modelViews,
  secondInteractionId,
} from './model-interaction-test-fixtures';

const observedSources: unknown[] = [];
const server = setupServer(
  http.get('/api/tasks/:task/diagram-sources', () =>
    HttpResponse.json([
      { source: { ...modelSource, version: 3 }, created_at: null, label: 'Черновик №3' },
      { source: modelSource, created_at: null, label: 'Черновик №2' },
    ]),
  ),
  http.post('/api/tasks/:task/diagram-views', () => HttpResponse.json({ views: modelViews })),
  http.post('/api/tasks/:task/model-view', async ({ request }) => {
    const body = (await request.json()) as { source: unknown; view_id: string };
    observedSources.push(body.source);
    return HttpResponse.json(
      body.view_id === interactionViewId ? interactionModelView : dataModelView,
    );
  }),
  http.post('/api/tasks/:task/model-data', async ({ request }) => {
    observedSources.push(await request.json());
    return HttpResponse.json(linkedModelData);
  }),
  http.post('/api/tasks/:task/model-interactions', async ({ request }) => {
    observedSources.push(await request.json());
    return HttpResponse.json(modelInteractions);
  }),
  http.get(
    '/api/tasks/:task/discussion-operations/:operation',
    () => new HttpResponse(null, { status: 404 }),
  ),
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

function Address() {
  const location = useLocation();
  return <output aria-label="Адрес">{location.search || location.pathname}</output>;
}

function mount(tab: string, extra: Record<string, string> = {}) {
  const query = new URLSearchParams({
    snapshot: JSON.stringify(modelSource),
    view: interactionViewId,
    tab,
    ...extra,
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
            <Route path="/tasks/:task/proposals/:id" element={<p>Проверка предложения</p>} />
          </Routes>
          <Address />
        </MemoryRouter>
      </TaskContext>
    </QueryClientProvider>,
  );
}

it('keeps the call initiator opposite to its response flow and opens the exact A05 arrow', async () => {
  mount('matrix');
  const matrix = await screen.findByRole('region', { name: 'Матрица вызовов' });
  const rows = within(matrix).getAllByRole('row');
  expect(rows).toHaveLength(3);
  expect(rows[1]).toHaveTextContent('Сервис загрузки данныхСистема учёта подразделений');
  expect(rows[1]).toHaveTextContent('HTTPS');
  expect(rows[1]).toHaveTextContent('443');
  expect(rows[1]).toHaveTextContent('Система учёта подразделений → Сервис загрузки данных');
  await userEvent.click(
    within(rows[1]!).getByRole('button', { name: 'На схеме: Запрос справочника' }),
  );
  const selected = screen.getByRole('region', { name: 'Выбранный вызов' });
  expect(selected).toHaveTextContent('Сервис загрузки данных → Система учёта подразделений');
  expect(selected).toHaveTextContent('HTTPS/443');
  expect(selected).toHaveTextContent('стрелка вызова выделена');
  const image = screen.getByRole('img', { name: 'Взаимодействия' });
  const svg = decodeURIComponent(image.getAttribute('src')!.split(',')[1]!);
  expect(svg).toContain(`data-selected-flow="${interactionId}"`);
  expect(svg).not.toContain(`data-selected-flow="${secondInteractionId}"`);
  expect(screen.getByRole('link', { name: 'Скачать SVG' })).toHaveAttribute(
    'href',
    `data:image/svg+xml;charset=utf-8,${encodeURIComponent(interactionSvg)}`,
  );
  expect(
    JSON.parse(
      new URLSearchParams(screen.getByRole('status', { name: 'Адрес' }).textContent).get(
        'snapshot',
      )!,
    ) as unknown,
  ).toEqual(modelSource);
});

it('follows call → response arrow → source → call on the same historical snapshot', async () => {
  mount('matrix');
  await userEvent.click(
    await screen.findByRole('button', { name: 'На схеме: Запрос справочника' }),
  );
  await userEvent.click(screen.getByText('Связанные потоки данных (1)'));
  await userEvent.click(
    within(screen.getByRole('region', { name: 'Выбранный вызов' })).getByRole('button', {
      name: 'Получение справочника',
    }),
  );
  const selected = await screen.findByRole('region', { name: 'Выбранный поток' });
  expect(selected).toHaveTextContent('Система учёта подразделений → Сервис загрузки данных');
  expect(screen.getByRole('status', { name: 'Адрес' })).toHaveTextContent(`edge=${firstFlowId}`);
  expect(screen.getByRole('status', { name: 'Адрес' })).toHaveTextContent(`view=${dataViewId}`);
  await userEvent.click(within(selected).getByRole('button', { name: 'Свойства и основание' }));
  const dialog = screen.getByRole('dialog', { name: 'Получение справочника' });
  expect(within(dialog).getByText('Готовность данных')).toBeVisible();
  expect(
    within(dialog).getByRole('link', { name: 'Открыть источник · BRD · раздел I · версия 1' }),
  ).toHaveAttribute('href', `/tasks/${modelData.task_id}/documents?version=source-v1`);
  await userEvent.click(within(dialog).getByRole('button', { name: /Открыть связанный вызов/ }));
  const call = screen.getByRole('dialog', { name: 'Запрос справочника' });
  expect(call).toHaveTextContent('HTTPS');
  expect(within(call).getByText('Обновить состав подразделений')).toBeVisible();
  expect(within(call).getByText('Справочник подразделений')).toBeVisible();
  expect(
    JSON.parse(
      new URLSearchParams(screen.getByRole('status', { name: 'Адрес' }).textContent).get(
        'snapshot',
      )!,
    ) as unknown,
  ).toEqual(modelSource);
});

it('shows systems and interface properties with identifiers collapsed and pins an interaction discussion', async () => {
  const commands: unknown[] = [];
  server.use(
    http.post('/api/tasks/:task/discussions', async ({ request }) => {
      commands.push(await request.json());
      return HttpResponse.json({
        id: '10000000-0000-4000-8000-000000000004',
        task_id: modelData.task_id,
        title: 'Обсуждение интерфейса',
        created_at: '2026-12-11T00:00:00Z',
      });
    }),
  );
  mount('catalog');
  const catalog = await screen.findByRole('region', { name: 'Каталог систем и интерфейсов' });
  expect(
    within(catalog).getByRole('button', { name: 'Система учёта подразделений' }),
  ).toBeVisible();
  await userEvent.click(
    within(catalog).getByRole('button', { name: 'API справочника подразделений' }),
  );
  const dialog = screen.getByRole('dialog', { name: 'API справочника подразделений' });
  expect(within(dialog).getByText('443')).toBeVisible();
  expect(within(dialog).getByText(`Предметный ID: ${interfaceId}`)).not.toBeVisible();
  await userEvent.click(within(dialog).getByRole('button', { name: 'Обсудить' }));
  await waitFor(() =>
    expect(screen.getByLabelText('Адрес').textContent).toBe(
      `/tasks/${modelData.task_id}/chats/10000000-0000-4000-8000-000000000004`,
    ),
  );
  expect(commands).toHaveLength(1);
  expect(commands).toEqual([
    expect.objectContaining({
      subject: {
        kind: 'model_data',
        design_scope: 'interactions',
        source: modelSource,
        subject_id: interfaceId,
        view_id: interactionViewId,
      },
    }),
  ]);
});

function connectionRequests(digest: string) {
  const commands: unknown[] = [];
  const chatId = proposalReceiptFixture().chat_id;
  server.use(
    http.get('/api/tasks/:task/chats', () => HttpResponse.json([])),
    http.post('/api/tasks/:task/chats', () =>
      HttpResponse.json({
        id: chatId,
        task_id: modelData.task_id,
        title: 'Параметры вызова',
        created_at: '2026-12-11T00:00:00Z',
        state: 'open',
      }),
    ),
    http.get('/api/tasks/:task/chats/:chat/proposal-choices', () =>
      HttpResponse.json({
        ...proposalChoicesFixture,
        base_version: modelSource.version,
        base_digest: digest,
        analysis_digest: 'b'.repeat(64),
        views: modelViews,
      }),
    ),
    http.post('/api/tasks/:task/chats/:chat/proposals', async ({ request }) => {
      commands.push(await request.json());
      return HttpResponse.json(proposalReceiptFixture());
    }),
  );
  return commands;
}

async function editPort(port: string) {
  const user = userEvent.setup();
  server.use(
    http.get('/api/tasks/:task/diagram-sources', () =>
      HttpResponse.json([{ source: modelSource, created_at: null, label: 'Черновик №2' }]),
    ),
  );
  mount('matrix');
  await user.click(
    await screen.findByRole('button', { name: /Изменить параметры вызова «Запрос справочника»/ }),
  );
  const editor = within(screen.getByRole('dialog', { name: 'Параметры вызова' }));
  expect(editor.getByLabelText('Интерфейс или метод')).toHaveValue('API справочника подразделений');
  expect(editor.getByLabelText('Протокол')).toHaveValue('HTTPS');
  const input = editor.getByLabelText('Порт');
  expect(input).toHaveValue('443');
  await user.clear(input);
  await user.type(input, port);
  await user.click(editor.getByRole('button', { name: 'Проверить изменения' }));
}

it('keeps older matrices read-only and offers the current draft before starting a change', async () => {
  mount('matrix');
  const matrix = await screen.findByRole('region', { name: 'Матрица вызовов' });
  expect(
    within(matrix).queryByRole('button', { name: /Изменить параметры/ }),
  ).not.toBeInTheDocument();
  expect(within(matrix).getByRole('link', { name: 'откройте текущий черновик' })).toHaveAttribute(
    'href',
    '/tasks/' + modelData.task_id + '/model?section=interactions&tab=matrix',
  );
});

it('prepares a proposal for just the changed port on the selected call', async () => {
  const commands = connectionRequests(modelSource.digest);
  await editPort('8443');
  expect(await screen.findByText('Проверка предложения')).toBeVisible();
  const command = dialogueSchema.parse(commands[0]);
  expect(command.operation_id).toMatch(/^[\da-f-]{36}$/);
  expect(commands).toEqual([
    {
      operation_id: command.operation_id,
      expected_version: modelSource.version,
      expected_digest: modelSource.digest,
      expected_base_head: proposalChoicesFixture.base_head,
      expected_observed_head: proposalChoicesFixture.observed_head,
      analysis_digest: 'b'.repeat(64),
      view_id: interactionViewId,
      subject_id: interactionId,
      intent: 'change',
      design_scope: 'architecture_dialogue',
      projection: 'interactions',
      confirm_evidence: true,
      request_text:
        'Изменить параметры вызова Сервис загрузки данных → Система учёта подразделений',
      connection_edit: { port: 8443 },
    },
  ]);
});

it('refuses to submit settings against a newer model while retaining the edit', async () => {
  const commands = connectionRequests('d'.repeat(64));
  await editPort('8443');
  expect(await screen.findByRole('alert')).toHaveTextContent('Откройте текущий черновик');
  expect(screen.getByLabelText('Порт')).toHaveValue('8443');
  expect(commands).toEqual([]);
});

it('shows a port range correction without creating a discussion', async () => {
  await editPort('65536');
  expect(screen.getByRole('alert')).toHaveTextContent('от 1 до 65535');
});

it('sends an interaction proposal scope and target rather than a data-flow command', async () => {
  const commands: unknown[] = [];
  const chatId = proposalReceiptFixture().chat_id;
  server.use(
    http.get('/api/tasks/:task/chats', () =>
      HttpResponse.json([
        {
          id: chatId,
          task_id: modelData.task_id,
          title: 'Интерфейс',
          created_at: '2026-12-11T00:00:00Z',
          state: 'open',
        },
      ]),
    ),
    http.get('/api/tasks/:task/chats/:chat/proposal-choices', () =>
      HttpResponse.json({ ...proposalChoicesFixture, base_version: 2, views: modelViews }),
    ),
    http.post('/api/tasks/:task/chats/:chat/proposals', async ({ request }) => {
      commands.push(await request.json());
      return HttpResponse.json(proposalReceiptFixture());
    }),
  );
  mount('matrix', { interaction: interactionId });
  const dialog = await screen.findByRole('dialog', { name: 'Запрос справочника' });
  await userEvent.click(within(dialog).getByRole('button', { name: 'Предложить изменение' }));
  await userEvent.selectOptions(
    within(dialog).getByRole('combobox', { name: 'Обсуждение для предложения' }),
    chatId,
  );
  await userEvent.selectOptions(
    await within(dialog).findByRole('combobox', { name: 'Требование' }),
    proposalChoicesFixture.requirements[0]!.id,
  );
  await userEvent.click(
    within(dialog).getByRole('checkbox', {
      name: 'Использовать как основание для этого предложения',
    }),
  );
  await userEvent.click(within(dialog).getByRole('button', { name: 'Получить предложение' }));
  await waitFor(() => expect(commands).toHaveLength(1));
  expect(commands[0]).toMatchObject({
    design_scope: 'interactions',
    interaction_subject_id: interactionId,
    data_subject_id: null,
    expected_version: 2,
    view_id: interactionViewId,
  });
});

it('retries the unavailable historical interaction snapshot without substituting current rows', async () => {
  let attempts = 0;
  server.use(
    http.post('/api/tasks/:task/model-interactions', async ({ request }) => {
      observedSources.push(await request.json());
      attempts += 1;
      return attempts === 1
        ? HttpResponse.json({ code: 'not_found' }, { status: 404 })
        : HttpResponse.json(modelInteractions);
    }),
  );
  mount('matrix');
  expect(await screen.findByRole('alert')).toHaveTextContent('Текущая модель не подставляется');
  expect(screen.queryByRole('region', { name: 'Матрица вызовов' })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Повторить' }));
  expect(await screen.findByRole('region', { name: 'Матрица вызовов' })).toHaveTextContent(
    'Запрос справочника',
  );
  expect(attempts).toBe(2);
});

it('keeps the first-interaction command available before calls or interface rows exist', async () => {
  server.use(
    http.post('/api/tasks/:task/model-interactions', () =>
      HttpResponse.json({
        ...modelInteractions,
        interfaces: [],
        interactions: [],
        diagram: { nodes: [], edges: [], views: [] },
      }),
    ),
  );
  mount('matrix', { view: dataViewId });
  await userEvent.click(await screen.findByRole('button', { name: 'Системы и вызовы' }));
  expect(screen.getByRole('region', { name: 'Матрица вызовов' })).toHaveTextContent(
    'взаимодействия ещё не описаны',
  );
  expect(screen.getByRole('button', { name: 'Предложить изменение взаимодействий' })).toBeEnabled();
});

it('keeps the content and display choices independent on a shared view', async () => {
  server.use(
    http.post('/api/tasks/:task/model-data', () =>
      HttpResponse.json({
        ...linkedModelData,
        diagram: { ...linkedModelData.diagram, views: modelInteractions.diagram.views },
      }),
    ),
  );
  mount('matrix', { section: 'interactions' });
  const content = within(await screen.findByRole('group', { name: 'Что показать' }));
  const display = within(screen.getByRole('navigation', { name: 'Как показать' }));
  expect(content.getByRole('button', { name: 'Системы и вызовы', pressed: true })).toBeVisible();
  expect(display.getByRole('button', { name: 'Матрица связей', current: 'page' })).toBeVisible();
  await userEvent.click(content.getByRole('button', { name: 'Данные и потоки' }));
  expect(
    await screen.findByRole('button', { name: 'Данные и потоки', pressed: true }),
  ).toBeVisible();
  expect(screen.getByRole('button', { name: 'Матрица связей', current: 'page' })).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Каталог объектов' }));
  expect(
    await screen.findByRole('button', { name: 'Каталог объектов', current: 'page' }),
  ).toBeVisible();
  expect(screen.getByRole('button', { name: 'Данные и потоки', pressed: true })).toBeVisible();
});

it('labels an imported mixed view without treating reverse data arrows as calls', async () => {
  server.use(
    http.post('/api/tasks/:task/model-view', () =>
      HttpResponse.json({
        ...interactionModelView,
        projection: {
          ...interactionModelView.projection,
          edges: [...interactionModelView.projection.edges, dataModelView.projection.edges[0]!],
        },
      }),
    ),
  );
  mount('diagram', { section: 'interactions', edge: interactionId });
  const legend = await screen.findByRole('group', { name: 'Направление стрелок' });
  expect(legend).toHaveTextContent('Вызов направлен от инициатора к получателю');
  expect(legend).toHaveTextContent('Данные идут от источника к получателю');
  await userEvent.click(await screen.findByRole('button', { name: 'Как читать схему' }));
  expect(
    within(screen.getByRole('dialog', { name: 'Как читать схему' })).getByText(
      /Смешанное представление/,
    ),
  ).toHaveTextContent('стрелки потоков — по движению данных');
  expect(screen.getByRole('region', { name: 'Выбранный вызов' })).toHaveTextContent(
    'Сервис загрузки данных → Система учёта подразделений',
  );
  await userEvent.click(screen.getByRole('button', { name: 'Вернуться к схеме' }));
  const svg = decodeURIComponent(
    screen.getByRole('img', { name: 'Взаимодействия' }).getAttribute('src')!.split(',')[1]!,
  );
  expect(svg).toContain(`data-selected-flow="${interactionId}"`);
  expect(svg).not.toContain(`data-selected-flow="${firstFlowId}"`);
});

it('explains that an unplaced interaction has no arrow while retaining its properties', async () => {
  server.use(
    http.post('/api/tasks/:task/model-interactions', () =>
      HttpResponse.json({
        ...modelInteractions,
        interactions: modelInteractions.interactions.map((row) => ({ ...row, usages: [] })),
      }),
    ),
  );
  mount('matrix');
  const matrix = await screen.findByRole('region', { name: 'Матрица вызовов' });
  expect(
    within(matrix).getByRole('button', { name: 'На схеме: Запрос справочника' }),
  ).toBeDisabled();
  await userEvent.click(within(matrix).getByRole('button', { name: 'Запрос справочника' }));
  const dialog = screen.getByRole('dialog', { name: 'Запрос справочника' });
  expect(within(dialog).getByText('HTTPS')).toBeVisible();
  expect(within(dialog).getByRole('button', { name: 'Показать на схеме' })).toBeDisabled();
});

it('rejects interaction rows from another task rather than displaying them in this workspace', async () => {
  server.use(
    http.post('/api/tasks/:task/model-interactions', () =>
      HttpResponse.json({ ...modelInteractions, task_id: '10000000-0000-4000-8000-000000000099' }),
    ),
  );
  mount('matrix');
  expect(await screen.findByRole('alert')).toHaveTextContent('Снимок относится к другой задаче');
  expect(screen.queryByRole('region', { name: 'Матрица вызовов' })).not.toBeInTheDocument();
});

it('shows the shared interface in A02 and opens its associated call on the same snapshot', async () => {
  mount('matrix', { view: dataViewId, section: 'data' });
  const matrix = await screen.findByRole('region', { name: 'Матрица потоков данных' });
  const call = within(matrix).getByRole('button', {
    name: 'Вызов для потока: Получение справочника',
  });
  expect(call).toHaveTextContent('Интерфейс: API справочника подразделений');
  await userEvent.click(call);
  expect(screen.getByRole('dialog', { name: 'Запрос справочника' })).toHaveTextContent('443');
  expect(
    JSON.parse(
      new URLSearchParams(screen.getByRole('status', { name: 'Адрес' }).textContent).get(
        'snapshot',
      )!,
    ) as unknown,
  ).toEqual(modelSource);
});
