import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import {
  proposalChoicesFixture,
  proposalReceiptFixture,
} from '../../shared/api/resources/proposal-test-fixtures';
import {
  revisedSketchFixture,
  sketchFixture,
} from '../../shared/api/resources/sketch-test-fixtures';
import {
  sketchCommandSchema,
  type SketchCommand,
  type SketchKind,
} from '../../shared/api/resources/sketches';
import { sessionStore } from '../../shared/storage/session-storage';
import { SketchCard } from './sketch-card';
import { SketchPicker } from './sketch-picker';

const server = setupServer(
  http.get('/api/tasks/:task/diagram-sources', () =>
    HttpResponse.json([{ source: sketchFixture.source, created_at: null, label: 'Черновик №7' }]),
  ),
  http.get('/api/tasks/:task/sketches/:id', ({ params }) =>
    HttpResponse.json(
      params.id === revisedSketchFixture.sketch_id ? revisedSketchFixture : sketchFixture,
    ),
  ),
  http.get('/api/tasks/:task/chats/:chat/proposal-choices', () =>
    HttpResponse.json(proposalChoicesFixture),
  ),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterEach(() => {
  server.resetHandlers();
  sessionStore.clear();
});
afterAll(() => server.close());

function show(content: React.ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(<QueryClientProvider client={client}>{content}</QueryClientProvider>);
}
async function fillSketch(button = 'Эскиз потоков данных') {
  await userEvent.click(screen.getByRole('button', { name: button }));
  await userEvent.selectOptions(
    await screen.findByRole('combobox', { name: 'Редакция для эскиза' }),
    await screen.findByRole('option', { name: 'Черновик №7' }),
  );
  await userEvent.type(
    screen.getByRole('textbox', { name: 'Что показать на эскизе' }),
    'Покажи загрузку справочника.',
  );
}

it.each<{ kind: SketchKind; button: string }>([
  { kind: 'data_flow', button: 'Эскиз потоков данных' },
  { kind: 'intersystem', button: 'Эскиз взаимодействий' },
])(
  'creates a $kind sketch from the explicitly selected immutable source',
  async ({ kind, button }) => {
    const commands: SketchCommand[] = [];
    server.use(
      http.post('/api/tasks/:task/chats/:chat/sketches', async ({ request }) => {
        commands.push(sketchCommandSchema.parse(await request.json()));
        return HttpResponse.json({
          ...sketchFixture,
          kind,
          graph: { ...sketchFixture.graph, kind },
        });
      }),
    );
    show(<SketchPicker taskId="task" chatId="chat" />);
    await fillSketch(button);
    await userEvent.click(screen.getByRole('button', { name: 'Подготовить эскиз' }));
    expect(await screen.findByText('Эскиз сохранён в истории обсуждения.')).toBeVisible();
    expect(commands).toEqual([
      {
        operation_id: commands[0]!.operation_id,
        source: sketchFixture.source,
        kind,
        instruction: 'Покажи загрузку справочника.',
        parent_sketch_id: null,
      },
    ]);
  },
);

it('recovers the exact command after an unknown result and reload even when its source leaves the current choices', async () => {
  const commands: SketchCommand[] = [];
  server.use(
    http.post('/api/tasks/:task/chats/:chat/sketches', async ({ request }) => {
      commands.push(sketchCommandSchema.parse(await request.json()));
      return HttpResponse.json({ code: 'sketch_generation_failed' }, { status: 503 });
    }),
  );
  const first = show(<SketchPicker taskId="task" chatId="chat" />);
  await fillSketch();
  await userEvent.click(screen.getByRole('button', { name: 'Подготовить эскиз' }));
  await screen.findByRole('button', { name: 'Проверить / повторить эскиз' });
  first.unmount();
  server.use(
    http.get('/api/tasks/:task/diagram-sources', () => HttpResponse.json([])),
    http.post('/api/tasks/:task/chats/:chat/sketches', async ({ request }) => {
      commands.push(sketchCommandSchema.parse(await request.json()));
      return HttpResponse.json(sketchFixture);
    }),
  );
  show(<SketchPicker taskId="task" chatId="chat" />);
  expect(screen.getByRole('textbox', { name: 'Что показать на эскизе' })).toHaveValue(
    'Покажи загрузку справочника.',
  );
  await userEvent.click(screen.getByRole('button', { name: 'Проверить / повторить эскиз' }));
  await screen.findByText('Эскиз сохранён в истории обсуждения.');
  expect(commands).toHaveLength(2);
  expect(commands[1]).toEqual(commands[0]);
});

it('aborts an in-flight request and retains its command for reconciliation', async () => {
  const commands: SketchCommand[] = [];
  server.use(
    http.post('/api/tasks/:task/chats/:chat/sketches', async ({ request }) => {
      commands.push(sketchCommandSchema.parse(await request.json()));
      await new Promise<void>((resolve) =>
        request.signal.addEventListener('abort', () => resolve(), { once: true }),
      );
      return HttpResponse.json(sketchFixture);
    }),
  );
  show(<SketchPicker taskId="task" chatId="chat" />);
  await fillSketch();
  await userEvent.click(screen.getByRole('button', { name: 'Подготовить эскиз' }));
  await waitFor(() => expect(commands).toHaveLength(1));
  await userEvent.click(screen.getByRole('button', { name: 'Остановить подготовку эскиза' }));
  expect(
    await screen.findByText('Запрос остановлен. Проверьте историю: результат мог сохраниться.'),
  ).toBeVisible();
  await screen.findByRole('button', { name: 'Проверить / повторить эскиз' });
  server.use(
    http.post('/api/tasks/:task/chats/:chat/sketches', async ({ request }) => {
      commands.push(sketchCommandSchema.parse(await request.json()));
      return HttpResponse.json(sketchFixture);
    }),
  );
  await userEvent.click(screen.getByRole('button', { name: 'Проверить / повторить эскиз' }));
  await screen.findByText('Эскиз сохранён в истории обсуждения.');
  expect(commands[1]).toEqual(commands[0]);
});

it('keeps the editable instruction after server validation rejects a command', async () => {
  server.use(
    http.post('/api/tasks/:task/chats/:chat/sketches', () =>
      HttpResponse.json(
        { detail: [{ loc: ['body', 'instruction'], type: 'string_too_long' }] },
        { status: 422 },
      ),
    ),
  );
  show(<SketchPicker taskId="task" chatId="chat" />);
  await fillSketch();
  await userEvent.click(screen.getByRole('button', { name: 'Подготовить эскиз' }));
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Проверьте запрос и выбранную редакцию.',
  );
  const input = screen.getByRole('textbox', { name: 'Что показать на эскизе' });
  expect(input).toBeEnabled();
  expect(input).toHaveValue('Покажи загрузку справочника.');
  expect(
    screen.queryByRole('button', { name: 'Проверить / повторить эскиз' }),
  ).not.toBeInTheDocument();
});

it('edits a saved sketch as a child of that exact version and retains the original artifact links', async () => {
  const commands: SketchCommand[] = [];
  server.use(
    http.post('/api/tasks/:task/chats/:chat/sketches', async ({ request }) => {
      commands.push(sketchCommandSchema.parse(await request.json()));
      return HttpResponse.json(revisedSketchFixture);
    }),
  );
  show(<SketchCard taskId={sketchFixture.task_id} sketchId={sketchFixture.sketch_id} />);
  await userEvent.click(await screen.findByRole('button', { name: 'Изменить эскиз' }));
  await userEvent.type(
    screen.getByRole('textbox', { name: 'Что изменить в эскизе' }),
    revisedSketchFixture.instruction,
  );
  await userEvent.click(screen.getByRole('button', { name: 'Получить исправленный эскиз' }));
  await screen.findByText('Эскиз сохранён в истории обсуждения.');
  expect(commands).toEqual([
    {
      operation_id: commands[0]!.operation_id,
      source: sketchFixture.source,
      kind: 'data_flow',
      instruction: revisedSketchFixture.instruction,
      parent_sketch_id: sketchFixture.sketch_id,
    },
  ]);
  expect(screen.getByRole('link', { name: 'Скачать SVG', hidden: true })).toHaveAttribute(
    'href',
    `/api/tasks/${sketchFixture.task_id}/sketches/${sketchFixture.sketch_id}/files/svg`,
  );
});

it('compares the stored parent and child with an accessible overlay and keeps hashes in technical details', async () => {
  show(<SketchCard taskId={sketchFixture.task_id} sketchId={revisedSketchFixture.sketch_id} />);
  await userEvent.click(await screen.findByRole('button', { name: 'Сравнить с исходным эскизом' }));
  const comparison = await screen.findByRole('region', { name: 'Сравнение эскизов' });
  expect(within(comparison).getByRole('img', { name: 'Вариант 1 · до' })).toHaveAttribute(
    'src',
    `/api/tasks/${sketchFixture.task_id}/sketches/${sketchFixture.sketch_id}/files/svg`,
  );
  expect(within(comparison).getByRole('img', { name: 'Вариант 2 · после' })).toHaveAttribute(
    'src',
    `/api/tasks/${sketchFixture.task_id}/sketches/${revisedSketchFixture.sketch_id}/files/svg`,
  );
  await userEvent.click(within(comparison).getByRole('button', { name: 'Наложение' }));
  const range = within(comparison).getByRole('slider', { name: 'Граница между изображениями' });
  fireEvent.change(range, { target: { value: '65' } });
  expect(range).toHaveAttribute('aria-valuetext', 'До 65%, после 35%');
  expect(screen.getByText(`Эскиз: ${revisedSketchFixture.sketch_id}`)).not.toBeVisible();
  expect(screen.getByText(`SHA-256 SVG: ${revisedSketchFixture.svg_digest}`)).not.toBeVisible();
  await userEvent.click(screen.getByText('Описание и основания'));
  await userEvent.click(screen.getByText('Диагностика для разработчика'));
  expect(screen.getByText(`Эскиз: ${revisedSketchFixture.sketch_id}`)).toBeVisible();
});

it('hands off the selected child only after confirming the current requirement and view', async () => {
  const commands: unknown[] = [];
  server.use(
    http.post('/api/tasks/:task/chats/:chat/proposals', async ({ request }) => {
      commands.push(await request.json());
      return HttpResponse.json(proposalReceiptFixture({ status: 'running' }));
    }),
  );
  show(<SketchCard taskId={sketchFixture.task_id} sketchId={revisedSketchFixture.sketch_id} />);
  await userEvent.click(await screen.findByRole('button', { name: 'Учесть эскиз в предложении' }));
  const form = screen.getByRole('region', { name: 'Предложение по выбранному эскизу' });
  await userEvent.selectOptions(
    await within(form).findByRole('combobox', { name: 'Требование' }),
    proposalChoicesFixture.requirements[0]!.id,
  );
  await userEvent.selectOptions(
    within(form).getByRole('combobox', { name: 'Логический вид' }),
    proposalChoicesFixture.views[0]!.id,
  );
  const submit = within(form).getByRole('button', { name: 'Получить предложение' });
  expect(submit).toBeDisabled();
  await userEvent.click(
    within(form).getByRole('checkbox', {
      name: 'Использовать как основание для этого предложения',
    }),
  );
  await userEvent.click(submit);
  await screen.findByText('Предложение сохранено в истории чата.');
  expect(commands).toEqual([
    expect.objectContaining({
      source_sketch_id: revisedSketchFixture.sketch_id,
      expected_version: 7,
      requirement_revision: 3,
      confirm_evidence: true,
      view_id: proposalChoicesFixture.views[0]!.id,
    }),
  ]);
});

it('keeps completed discussions readable while hiding sketch edit and proposal actions', async () => {
  show(<SketchCard taskId={sketchFixture.task_id} sketchId={sketchFixture.sketch_id} readOnly />);
  await screen.findByRole('heading', { name: sketchFixture.graph.title });
  await userEvent.tab();
  expect(screen.getByRole('button', { name: 'Рассмотреть схему' })).toHaveFocus();
  await userEvent.tab();
  expect(
    screen.getByRole('region', {
      name: `Прокрутка эскиза: ${sketchFixture.graph.title} · вариант ${sketchFixture.version}`,
    }),
  ).toHaveFocus();
  expect(screen.getByRole('link', { name: 'Скачать SVG', hidden: true })).not.toBeVisible();
  expect(screen.getByRole('button', { name: 'Рассмотреть схему' })).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Изменить эскиз' })).not.toBeInTheDocument();
  expect(
    screen.queryByRole('button', { name: 'Учесть эскиз в предложении' }),
  ).not.toBeInTheDocument();
});
