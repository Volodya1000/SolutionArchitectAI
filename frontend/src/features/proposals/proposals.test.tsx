import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { webcrypto } from 'node:crypto';
import { MemoryRouter, Route, Routes } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { zDraftView } from '../../shared/api/generated/zod.gen';
import {
  proposalChoicesFixture,
  proposalFixture,
  proposalProgressFixture,
  proposalReceiptFixture,
} from '../../shared/api/resources/proposal-test-fixtures';
import { createTaskScope, TaskContext } from '../../shared/api/scope/task-context';
import {
  fixtureId,
  storedModelProfileFixture,
} from '../../shared/api/resources/test-network-fixtures';
import { sessionStore } from '../../shared/storage/session-storage';
import { Proposals } from './proposals';

const taskId = fixtureId('task');
const runId = fixtureId('own-analysis');
const basis = zDraftView.parse({
  task_id: taskId,
  version: 2,
  last_valid_version: 2,
  raw_json: '{}',
  canonical_json: '{}',
  author_id: fixtureId('architect'),
  author_name: 'Архитектор',
  created_at: '2026-12-09T12:00:00Z',
  base_head: 'a'.repeat(40),
  validation: { valid: true, issues: [] },
  model: {
    workspace_id: fixtureId('workspace'),
    name: 'Мои платежи',
    check_report: {
      freshness: 'stale',
      checks: [],
      input_digest: null,
      approval: {
        status: 'not_requested',
        note: 'Проверки ещё не запускались',
        input_digest: null,
      },
    },
    scope: null,
    analysis: {
      run_id: runId,
      cycle: 2,
      resume_version: 3,
      digest: 'b'.repeat(64),
      requirement_refs: [],
      completed_at: '2026-12-09T12:00:00Z',
      history_id: null,
    },
  },
});
const clarification = {
  run_id: runId,
  history_id: fixtureId('history'),
  cycle: 2,
  resume_version: 3,
  initialized: false,
  resume_pending: false,
  questions: [],
  decisions: [],
  risks: [],
  requirements: [],
  completed_cycles: [],
  conflict_assessments: [],
  metadata: null,
};
const server = setupServer(
  http.get('/api/tasks/:task/chats', () => HttpResponse.json([])),
  http.get('/api/tasks/:task/proposals', () => HttpResponse.json([])),
  http.get('/api/tasks/:task/architecture-draft', () => new HttpResponse(null, { status: 404 })),
  http.get('/api/tasks/:task/extractions/history', () =>
    HttpResponse.json({ items: [], has_more: false }),
  ),
  http.get('/api/tasks/:task/extractions/:run', () => new HttpResponse(null, { status: 404 })),
  http.get('/api/tasks/:task/extractions/:run/clarifications', () =>
    HttpResponse.json(clarification),
  ),
  http.get('/api/tasks/:task/proposals/:proposal/status', () =>
    HttpResponse.json(proposalProgressFixture()),
  ),
  http.get('/api/tasks/:task/proposals/:proposal', () => HttpResponse.json(proposalFixture)),
);
beforeAll(() => {
  server.listen({ onUnhandledFrame: 'error' });
  Object.defineProperty(globalThis.crypto, 'subtle', {
    value: webcrypto.subtle,
    configurable: true,
  });
});
afterEach(() => {
  server.resetHandlers();
  sessionStore.clear();
});
afterAll(() => server.close());
function show(path = `/tasks/${taskId}/proposals`) {
  return render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
        })
      }
    >
      <TaskContext value={createTaskScope(taskId)}>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path="/tasks/:task/proposals" element={<Proposals />} />
            <Route path="/tasks/:task/proposals/:proposalId" element={<Proposals />} />
          </Routes>
        </MemoryRouter>
      </TaskContext>
    </QueryClientProvider>,
  );
}
it('explains the clean entry and keeps the upload link in the selected task', async () => {
  show();
  expect(await screen.findByText('Сначала извлеките требования из документа.')).toBeVisible();
  expect(screen.getByRole('link', { name: 'Загрузить BRD' })).toHaveAttribute(
    'href',
    `/tasks/${taskId}/documents`,
  );
  expect(screen.queryByRole('heading', { name: 'История предложений' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Получить предложение' })).not.toBeInTheDocument();
});
it('opens the same saved card through its immutable task URL and links the originating discussion', async () => {
  server.use(
    http.get('/api/tasks/:task/proposals', () => HttpResponse.json([proposalFixture])),
    http.get('/api/tasks/:task/proposals/:proposal', () =>
      HttpResponse.json({
        ...proposalFixture,
        requirement: {
          ...proposalFixture.requirement,
          sources: proposalFixture.requirement.sources.map((source) => ({
            ...source,
            view_url: `/documents?version=${fixtureId('own-version')}`,
          })),
        },
      }),
    ),
  );
  show();
  const list = await screen.findByRole('list');
  const link = within(list).getByRole('link', { name: proposalFixture.request_text });
  expect(link).toHaveAttribute('href', `/tasks/${taskId}/proposals/${proposalFixture.proposal_id}`);
  await userEvent.click(link);
  expect(
    await screen.findByRole('article', { name: 'Предложение изменения модели' }),
  ).toBeVisible();
  expect(screen.getAllByRole('link', { name: 'Исходное обсуждение' })[0]).toHaveAttribute(
    'href',
    `/tasks/${taskId}/chats/${proposalFixture.chat_id}#proposal-${proposalFixture.proposal_id}`,
  );
});
it('validates an uploaded catalogue and sends only the chosen named objects with the exact basis', async () => {
  const commands: unknown[] = [];
  server.use(
    http.get('/api/tasks/:task/architecture-draft', () => HttpResponse.json(basis)),
    http.post('/api/tasks/:task/architecture-draft/import-catalog', async ({ request }) => {
      commands.push(await request.json());
      return HttpResponse.json(basis);
    }),
  );
  show();
  await userEvent.click(await screen.findByText('Импортировать готовый каталог JSON'));
  const upload = await screen.findByLabelText('Файл каталога JSON');
  expect(screen.getByRole('button', { name: 'Скачать шаблон каталога' })).toBeVisible();
  await userEvent.upload(upload, new File(['{}'], 'broken.json', { type: 'application/json' }));
  expect(await screen.findByText(/Не удалось прочитать каталог/)).toBeVisible();
  const systemId = fixtureId('own-system');
  const workerId = fixtureId('own-worker');
  const catalog = {
    objects: [
      { id: systemId, name: 'Платежи', kind: 'system' },
      { id: workerId, name: 'Сверка', kind: 'component', owner_id: systemId },
    ],
  };
  await userEvent.upload(
    upload,
    new File([JSON.stringify(catalog)], 'payments.json', { type: 'application/json' }),
  );
  await userEvent.click(screen.getByRole('checkbox', { name: new RegExp('Сверка') }));
  await userEvent.clear(screen.getByRole('textbox', { name: 'Название первого вида' }));
  await userEvent.type(
    screen.getByRole('textbox', { name: 'Название первого вида' }),
    'Обзор платежей',
  );
  await userEvent.click(
    screen.getByRole('button', { name: 'Проверить и сохранить каталог с видом' }),
  );
  await waitFor(() => expect(commands).toHaveLength(1));
  expect(commands[0]).toMatchObject({
    expected_version: 2,
    expected_analysis_id: runId,
    expected_cycle: 2,
    expected_digest: '44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a',
    view_name: 'Обзор платежей',
    object_ids: [systemId],
    catalog,
  });
});

it('retains a child revision link when its parent has been superseded', async () => {
  const childId = fixtureId('child-revision');
  server.use(
    http.get('/api/tasks/:task/proposals', () =>
      HttpResponse.json([
        { ...proposalFixture, status: 'superseded' },
        {
          ...proposalFixture,
          proposal_id: childId,
          parent_proposal_id: proposalFixture.proposal_id,
          request_text: 'Уточнить альтернативу',
        },
      ]),
    ),
  );
  show(`/tasks/${taskId}/proposals/${proposalFixture.proposal_id}`);
  expect(
    await screen.findByRole('link', { name: 'Открыть исправленное предложение' }),
  ).toHaveAttribute('href', `/tasks/${taskId}/proposals/${childId}`);
});

it('keeps the latest selected catalogue when an earlier file finishes reading late', async () => {
  server.use(http.get('/api/tasks/:task/architecture-draft', () => HttpResponse.json(basis)));
  show();
  await userEvent.click(await screen.findByText('Импортировать готовый каталог JSON'));
  const upload = await screen.findByLabelText('Файл каталога JSON');
  const first = JSON.stringify({
    objects: [{ id: fixtureId('slow-catalogue'), name: 'Поздний первый каталог', kind: 'system' }],
  });
  const second = JSON.stringify({
    objects: [
      { id: fixtureId('current-catalogue'), name: 'Выбранный второй каталог', kind: 'system' },
    ],
  });
  let finishFirstRead: (value: string) => void = () => {
    throw new Error('First read has not started');
  };
  const firstRead = new Promise<string>((resolve) => {
    finishFirstRead = resolve;
  });
  const firstFile = new File([first], 'slow.json', { type: 'application/json' });
  Object.defineProperty(firstFile, 'text', { value: () => firstRead });
  await userEvent.upload(upload, firstFile);
  await userEvent.upload(upload, new File([second], 'current.json', { type: 'application/json' }));
  const catalog = within(
    screen.getByRole('region', { name: 'Корпоративный каталог и первый вид' }),
  );
  expect(await catalog.findByText('Выбранный второй каталог')).toBeVisible();
  await act(async () => {
    finishFirstRead(first);
    await firstRead;
  });
  expect(catalog.getByText('Выбранный второй каталог')).toBeVisible();
  expect(catalog.queryByText('Поздний первый каталог')).not.toBeInTheDocument();
});

it.each([
  ['run=' + fixtureId('other-analysis'), false],
  ['run=' + runId + '&cycle=1&resume=3', false],
  ['run=' + runId + '&cycle=2&resume=2', false],
  ['run=' + runId + '&cycle=2&resume=3', true],
] as const)(
  'only offers the prepared draft for matching requirements (%s)',
  async (query, matches) => {
    server.use(http.get('/api/tasks/:task/architecture-draft', () => HttpResponse.json(basis)));
    show(`/tasks/${taskId}/proposals?${query}`);
    expect(
      await screen.findByRole('heading', { name: 'Требования для проектирования' }),
    ).toBeVisible();
    if (matches) {
      expect(await screen.findByRole('button', { name: 'Предложить архитектуру' })).toBeEnabled();
    } else {
      expect(screen.queryByText('Импортировать готовый каталог JSON')).not.toBeInTheDocument();
    }
  },
);
it('opens the existing proposal list first and reveals preparation only on request', async () => {
  server.use(http.get('/api/tasks/:task/proposals', () => HttpResponse.json([proposalFixture])));
  show();
  expect(await screen.findByRole('link', { name: proposalFixture.request_text })).toBeVisible();
  expect(
    screen.queryByRole('heading', { name: 'Требования для проектирования' }),
  ).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Подготовить новое предложение' }));
  expect(
    await screen.findByRole('heading', { name: 'Требования для проектирования' }),
  ).toBeVisible();
});

it('keeps preparation immediately available for an explicit completed-analysis entry', async () => {
  server.use(http.get('/api/tasks/:task/proposals', () => HttpResponse.json([proposalFixture])));
  show(`/tasks/${taskId}/proposals?run=${runId}`);
  expect(
    await screen.findByRole('heading', { name: 'Требования для проектирования' }),
  ).toBeVisible();
  expect(
    screen.queryByRole('button', { name: 'Подготовить новое предложение' }),
  ).not.toBeInTheDocument();
});

function existingModelDiscussion() {
  const chat = {
    id: proposalFixture.chat_id,
    task_id: taskId,
    title: 'Перенос архива',
    created_at: basis.created_at,
  };
  const draft = zDraftView.parse({
    ...basis,
    model: {
      ...basis.model,
      objects: [
        {
          id: fixtureId('archive'),
          name: 'Архив',
          kind: 'system',
          alias: null,
          owner_id: null,
          platform_id: null,
          storage_id: null,
          attributes: [{ name: 'design_origin', value: 'archive' }],
          approval: {},
          quality: {},
          provenance: { kind: 'ai', author: 'Проектировщик' },
        },
      ],
      views: [
        {
          id: proposalFixture.view_id,
          name: 'Платежи и архив',
          folder_id: fixtureId('folder'),
          viewpoint: 'logical',
          renderer: {
            canvas: null,
            direction: null,
            engine: null,
            image: null,
            layout: null,
            source: null,
          },
        },
      ],
    },
  });
  server.use(
    http.get('/api/tasks/:task/architecture-draft', () => HttpResponse.json(draft)),
    http.get('/api/tasks/:task/proposals', () => HttpResponse.json([proposalFixture])),
    http.get('/api/tasks/:task/chats', () => HttpResponse.json([chat])),
    http.get('/api/tasks/:task/chats/:chat/proposal-choices', () =>
      HttpResponse.json({ ...proposalChoicesFixture, base_version: basis.version }),
    ),
  );
  return chat;
}

it('opens a linked element discussion and restores its saved request', async () => {
  const chat = existingModelDiscussion();
  const link = `/tasks/${taskId}/proposals?chat=${chat.id}`;
  const first = show(link);
  const request = await screen.findByRole('textbox', { name: 'Запрос изменения' });
  expect(request).toBeVisible();
  expect(screen.getByRole('combobox', { name: 'Обсуждение для предложения' })).toHaveValue(chat.id);
  await userEvent.type(request, 'Добавить архив');
  first.unmount();
  show(link);
  expect(await screen.findByRole('textbox', { name: 'Запрос изменения' })).toHaveValue(
    'Добавить архив',
  );
});

it('keeps a linked architecture rebuild separate from an element request', async () => {
  const chat = existingModelDiscussion();
  show(`/tasks/${taskId}/proposals?rebuildChat=${chat.id}`);
  expect(
    await screen.findByRole('button', { name: 'Обновить архитектуру по требованиям' }),
  ).toBeEnabled();
  const picker = screen.getByLabelText('Обсуждение для предложения');
  expect(picker).not.toBeVisible();
  await userEvent.click(screen.getByText('Изменить отдельный элемент модели'));
  expect(picker).toBeVisible();
  expect(picker).toHaveValue('');
  expect(screen.queryByRole('textbox', { name: 'Запрос изменения' })).not.toBeInTheDocument();
});

it('starts a rebuild exactly once in the newly created discussion from proposal history', async () => {
  const chat = {
    ...existingModelDiscussion(),
    title: 'Пересмотр схем · черновик №' + basis.version,
  };
  const other = { ...chat, id: fixtureId('manual-chat'), title: 'Проектирование архитектуры' };
  const requests: unknown[] = [];
  let created = false;
  server.use(
    http.get('/api/tasks/:task/chats', () => HttpResponse.json(created ? [other, chat] : [other])),
    http.post('/api/tasks/:task/chats', () => {
      created = true;
      return HttpResponse.json(chat, { status: 201 });
    }),
    http.post('/api/tasks/:task/chats/:chat/proposals', async ({ params, request }) => {
      requests.push({ chatId: params['chat'], body: await request.json() });
      return HttpResponse.json(proposalReceiptFixture(), { status: 202 });
    }),
  );
  show();
  await userEvent.click(
    await screen.findByRole('button', { name: 'Подготовить новое предложение' }),
  );
  await userEvent.click(
    await screen.findByRole('button', { name: 'Обновить архитектуру по требованиям' }),
  );
  expect(
    await screen.findByRole('article', { name: 'Предложение изменения модели' }),
  ).toBeVisible();
  expect(requests).toHaveLength(1);
  expect(requests[0]).toMatchObject({
    chatId: chat.id,
    body: {
      design_scope: 'initial_architecture',
      expected_version: basis.version,
      replace_existing: true,
    },
  });
});

it('never substitutes another discussion for a closed rebuild link', async () => {
  const chat = existingModelDiscussion();
  const other = { ...chat, id: fixtureId('another-chat'), title: 'Проектирование архитектуры' };
  server.use(
    http.get('/api/tasks/:task/chats', () =>
      HttpResponse.json([{ ...chat, state: 'closed' }, other]),
    ),
  );
  show(`/tasks/${taskId}/proposals?rebuildChat=${chat.id}`);
  const resume = await screen.findByRole('link', { name: 'Открыть обсуждение и возобновить тему' });
  expect(resume).toBeVisible();
  expect(resume).toHaveAttribute('href', `/tasks/${taskId}/chats/${chat.id}`);
  expect(screen.queryByRole('button', { name: 'Обновить архитектуру по требованиям' })).toBeNull();
});

it.each([
  { processed: 189, warnings: [], ready: true },
  { processed: 188, warnings: [], ready: false },
  { processed: 189, warnings: ['pdf_pages_without_text:2'], ready: false },
  { processed: 189, warnings: ['unknown_warning'], ready: false },
])(
  'requires explicit acceptance of a fully processed PDF ($processed, $warnings)',
  async ({ processed, warnings, ready }) => {
    const commands: unknown[] = [];
    const completed = {
      id: runId,
      status: 'completed',
      progress: { completed_parts: 1, total_parts: 1 },
      error_code: null,
      created_at: basis.created_at,
      model: 'fake',
      model_profile: storedModelProfileFixture,
      contract_version: 'requirements-8',
      prompt_version: 'extract-18',
      pipeline_versions: null,
      current_pipeline_versions: null,
      version_ids: [fixtureId('pdf-v1')],
      coverage: {
        complete: false,
        processed_fragments: processed,
        total_fragments: 189,
        warnings: ['pdf_layout_and_tables_require_manual_review', ...warnings],
      },
      requirements: [],
    };
    server.use(
      http.get(
        '/api/tasks/:task/document-versions/:version',
        () => new HttpResponse(null, { status: 404 }),
      ),
      http.get('/api/tasks/:task/extractions/:run', () => HttpResponse.json(completed)),
      http.get('/api/tasks/:task/extractions/:run/clarifications', () =>
        HttpResponse.json({
          ...clarification,
          initialized: true,
          completed_cycles: [
            { cycle: 2, completed_at: basis.created_at, requirements: [], decision_ids: [] },
          ],
        }),
      ),
      http.post('/api/tasks/:task/architecture-draft/import-analysis', async ({ request }) => {
        commands.push(await request.json());
        return HttpResponse.json(basis);
      }),
    );
    show(`/tasks/${taskId}/proposals?run=${runId}&cycle=2&resume=3`);
    const accept = await screen.findByRole('button', { name: 'Подготовить черновик' });
    expect(screen.getByText(/PDF: порядок текста и таблицы/)).toBeVisible();
    expect(screen.queryByRole('checkbox', { name: /Использовать анализ/ })).not.toBeInTheDocument();
    expect(commands).toHaveLength(0);
    if (!ready) {
      expect(accept).toBeDisabled();
      return;
    }
    expect(accept).toBeEnabled();
    await userEvent.click(accept);
    await waitFor(() => expect(commands).toHaveLength(1));
    expect(commands[0]).toMatchObject({
      expected_version: 0,
      run_id: runId,
      expected_cycle: 2,
      expected_resume_version: 3,
    });
  },
);
it('guides a legacy task to preparation before offering any chat or design command', async () => {
  server.use(
    http.get('/api/tasks/:task/architecture-draft', () =>
      HttpResponse.json({ ...basis, base_head: null }),
    ),
    http.get('/api/tasks/:task/architecture/history', () =>
      HttpResponse.json({
        status: {
          binding: {
            task_id: taskId,
            project_id: fixtureId('project'),
            workspace_id: fixtureId('workspace'),
            repository_id: fixtureId('repository'),
            branch_ref: null,
            base_main_sha: null,
            head_sha: null,
            git_state: 'uninitialized',
          },
          planned_branch_ref: 'refs/heads/task/catalog-' + taskId,
          observed_head: null,
          published_draft_version: null,
          published_head: null,
          draft_version: 2,
          draft_base: null,
          pending_operations: [],
        },
        observed_main_head: null,
        drafts: [],
        publications: [],
      }),
    ),
  );
  show();
  expect(await screen.findByRole('button', { name: 'Подготовить ветку Git' })).toBeEnabled();
  expect(screen.getByText('task/catalog-' + taskId)).toBeVisible();
  expect(screen.queryByLabelText('Обсуждение для предложения')).toBeNull();
});
