import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { webcrypto } from 'node:crypto';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it, vi } from 'vitest';
import {
  extractionRetrySchema,
  type ExtractionRetryCommand,
} from '../../shared/api/resources/extraction-retry';
import type { ExtractionSummary } from '../../shared/api/resources/extractions';
import { TaskContext, createTaskScope } from '../../shared/api/scope/task-context';
import { fixtureId } from '../../shared/api/resources/test-network-fixtures';
import { useExtractionStatus } from '../../shared/api/queries/use-extraction-history';
import { sessionStore } from '../../shared/storage/session-storage';
import { ExtractionRetry } from './extraction-retry';
import { Requirements } from './requirements';
import {
  failedExtraction,
  otherRetryTaskId,
  retryAvailable,
  retryTaskId,
} from './extraction-retry-test-fixtures';

const root = `/api/tasks/${retryTaskId}/extractions/${failedExtraction.id}`;
const action = 'Продолжить анализ · повтор 1 из 2';
const verify = 'Проверить / повторить исходную команду';
const server = setupServer(http.get(`${root}/retry`, () => HttpResponse.json(retryAvailable)));
beforeAll(() => {
  vi.stubGlobal('crypto', webcrypto);
  server.listen({ onUnhandledFrame: 'error' });
});
afterEach(() => {
  server.resetHandlers();
  sessionStore.remove(`extraction-retry:${retryTaskId}:${failedExtraction.id}`);
});
afterAll(() => {
  server.close();
  vi.unstubAllGlobals();
});

function receipt(command: ExtractionRetryCommand, runId = failedExtraction.id) {
  return {
    operation_id: command.operation_id,
    run_id: runId,
    retry_number: 1,
    expected_requests: command.expected_requests,
    status: 'queued',
  };
}
function show(run: ExtractionSummary = failedExtraction) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <TaskContext.Provider value={createTaskScope(retryTaskId)}>
        <MemoryRouter>
          <ExtractionRetry run={run} runId={run.id} />
        </MemoryRouter>
      </TaskContext.Provider>
    </QueryClientProvider>,
  );
}

it('preserves a source correction and its reason after a lost response and remount', async () => {
  const source = {
    file_id: fixtureId('correction-file'),
    version_id: fixtureId('correction-version'),
    sha256: 'a'.repeat(64),
    fragment_id: fixtureId('wrong-fragment'),
    locator: { kind: 'lines', start: 7, end: 7, section: 'Восстановление', path: '' },
    quote: 'Возобновить только после проверки.',
    status: 'unverified',
    reason: 'quote_not_in_context',
  };
  const target = {
    ...source,
    fragment_id: fixtureId('right-fragment'),
    status: 'verified',
    reason: null,
    locator: { ...source.locator, start: 8, end: 8 },
  };
  const failureId = fixtureId('evidence-failure');
  const commands: ExtractionRetryCommand[] = [];
  server.use(
    http.get(`${root}/retry`, () =>
      HttpResponse.json({
        ...retryAvailable,
        phase: 'clarifications',
        saved_requirements: 53,
        verified_requirements: 52,
        failure: {
          id: failureId,
          stage: 'clarification_questions',
          source,
          matching_sources: [
            {
              ...target,
              fragment_id: fixtureId('alternative-fragment'),
              locator: { ...source.locator, start: 6, end: 6 },
            },
            target,
          ],
          requests: 12,
        },
      }),
    ),
    http.post(`${root}/retry`, async ({ request }) => {
      const command = extractionRetrySchema.parse(await request.json());
      commands.push(command);
      return commands.length === 1
        ? HttpResponse.error()
        : HttpResponse.json(receipt(command), { status: 202 });
    }),
  );
  const user = userEvent.setup();
  const first = show({ ...failedExtraction, error_code: 'evidence_invalid' });
  expect(await screen.findByText(/Кандидатов сохранено: 53/)).toBeVisible();
  expect(screen.getByRole('link', { name: 'Открыть проблемный фрагмент' })).toHaveAttribute(
    'href',
    `/tasks/${retryTaskId}/documents?version=${source.version_id}&fragment=${source.fragment_id}&run=${failedExtraction.id}`,
  );
  expect(screen.getByText('Строка 7 · Восстановление')).not.toBeVisible();
  await user.click(screen.getByText('Место в документе'));
  expect(screen.getByText('Строка 7 · Восстановление')).toBeVisible();
  const save = screen.getByRole('button', { name: 'Сохранить привязку и продолжить' });
  const reason = screen.getByRole('textbox', { name: 'Причина исправления' });
  const selected = { name: 'Проверить выбранный источник' };
  expect(save).toBeDisabled();
  expect(screen.queryByRole('link', selected)).not.toBeInTheDocument();
  await user.type(reason, 'Сверено');
  expect(save).toBeDisabled();
  await user.clear(reason);
  expect(screen.getByRole('option', { name: 'Фрагмент 1' })).toHaveValue(
    fixtureId('alternative-fragment'),
  );
  expect(screen.getByRole('option', { name: 'Фрагмент 2' })).toHaveValue(target.fragment_id);
  await user.selectOptions(
    screen.getByRole('combobox', { name: 'Правильный фрагмент' }),
    target.fragment_id,
  );
  expect(screen.getByRole('link', selected)).toHaveAttribute(
    'href',
    `/tasks/${retryTaskId}/documents?version=${target.version_id}&fragment=${target.fragment_id}&run=${failedExtraction.id}`,
  );
  await user.type(reason, '  ');
  expect(save).toBeDisabled();
  await user.type(reason, 'Сверен соседний абзац ');
  expect(save).toBeEnabled();
  await user.click(save);
  expect(await screen.findByRole('button', { name: verify })).toBeEnabled();
  first.unmount();
  show({ ...failedExtraction, status: 'completed' });
  await user.click(screen.getByRole('button', { name: verify }));
  expect(await screen.findByText(/Команда повтора №1 принята/)).toBeVisible();
  expect(commands).toHaveLength(2);
  expect(commands[1]).toEqual(commands[0]);
  expect(commands[0]?.source_correction).toEqual({
    failure_id: failureId,
    fragment_id: target.fragment_id,
    reason: 'Сверен соседний абзац',
  });
});

it('explains an invalid requirement reference and offers the failed-step retry without a fabricated source', async () => {
  server.use(
    http.get(`${root}/retry`, () =>
      HttpResponse.json({
        ...retryAvailable,
        phase: 'clarifications',
        failure: {
          id: fixtureId('unknown-requirement-failure'),
          stage: 'clarification_questions',
          reason: 'invalid_requirement_reference',
          requests: 12,
          matching_sources: [],
          source: {
            file_id: null,
            version_id: null,
            sha256: null,
            fragment_id: '',
            locator: null,
            quote: '',
            status: 'unverified',
            reason: 'questions.0.requirement_ids: unknown dependent requirement',
          },
        },
      }),
    ),
  );
  show({ ...failedExtraction, error_code: 'evidence_invalid' });
  expect(
    await screen.findByText(/Уточнение ссылается на требование вне выбранного контекста/),
  ).toBeVisible();
  expect(screen.getByRole('button', { name: action })).toBeEnabled();
  expect(
    screen.queryByRole('link', { name: /Открыть проблемный фрагмент/ }),
  ).not.toBeInTheDocument();
  expect(
    screen.queryByRole('button', { name: 'Сохранить привязку и продолжить' }),
  ).not.toBeInTheDocument();
  expect(screen.queryByText(/questions\.0\.requirement_ids/)).not.toBeInTheDocument();
});

it('can verify a saved command when history and current status cannot be read', async () => {
  const command: ExtractionRetryCommand = {
    operation_id: fixtureId('retry-without-status'),
    expected_requests: 12,
  };
  sessionStore.set(
    `extraction-retry:${retryTaskId}:${failedExtraction.id}`,
    JSON.stringify(command),
  );
  server.use(
    http.get(
      `/api/tasks/${retryTaskId}/extractions/history`,
      () => new HttpResponse(null, { status: 503 }),
    ),
    http.get(`${root}/status`, () => new HttpResponse(null, { status: 503 })),
    http.post(`${root}/retry`, async ({ request }) => {
      expect(extractionRetrySchema.parse(await request.json())).toEqual(command);
      return HttpResponse.json(receipt(command), { status: 202 });
    }),
  );
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter initialEntries={[`/requirements?run=${failedExtraction.id}`]}>
        <TaskContext.Provider value={createTaskScope(retryTaskId)}>
          <Requirements />
        </TaskContext.Provider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await userEvent.click(await screen.findByRole('button', { name: verify }));
  expect(await screen.findByText(/Команда повтора №1 принята/)).toBeVisible();
  expect(screen.queryByText('Извлечение завершено', { exact: true })).not.toBeInTheDocument();
});

it('recovers a lost response after remount with the same operation and request count even if the run has finished', async () => {
  const commands: ExtractionRetryCommand[] = [];
  server.use(
    http.post(`${root}/retry`, async ({ request }) => {
      const command = extractionRetrySchema.parse(await request.json());
      commands.push(command);
      return commands.length === 1
        ? HttpResponse.error()
        : HttpResponse.json(receipt(command), { status: 202 });
    }),
  );
  const user = userEvent.setup();
  const first = show();
  await user.click(await screen.findByRole('button', { name: action }));
  expect(await screen.findByRole('button', { name: verify })).toBeEnabled();
  expect(screen.getByText(commands[0]!.operation_id, { exact: true })).not.toBeVisible();
  first.unmount();
  show({ ...failedExtraction, status: 'completed' });
  await user.click(screen.getByRole('button', { name: verify }));
  expect(await screen.findByText(/Команда повтора №1 принята/)).toBeVisible();
  expect(commands).toHaveLength(2);
  expect(commands[1]).toEqual(commands[0]);
  expect(commands[0]?.expected_requests).toBe(12);
  expect(screen.queryByRole('button', { name: verify })).not.toBeInTheDocument();
});

it('retains the uncertain operation across a temporary loss of permission before confirming its original receipt', async () => {
  const commands: ExtractionRetryCommand[] = [];
  server.use(
    http.post(`${root}/retry`, async ({ request }) => {
      const command = extractionRetrySchema.parse(await request.json());
      commands.push(command);
      if (commands.length === 1) return HttpResponse.error();
      if (commands.length === 2)
        return HttpResponse.json({ code: 'permission_denied' }, { status: 403 });
      return HttpResponse.json(receipt(command), { status: 202 });
    }),
  );
  const user = userEvent.setup();
  show();
  await user.click(await screen.findByRole('button', { name: action }));
  await user.click(await screen.findByRole('button', { name: verify }));
  await waitFor(() =>
    expect(screen.getByRole('alert')).toHaveTextContent('У вас нет права продолжать анализ'),
  );
  expect(screen.getByRole('button', { name: verify })).toBeEnabled();
  expect(
    JSON.parse(
      sessionStore.get(`extraction-retry:${retryTaskId}:${failedExtraction.id}`) ?? 'null',
    ),
  ).toEqual(commands[0]);
  await user.click(screen.getByRole('button', { name: verify }));
  expect(await screen.findByText(/Команда повтора №1 принята/)).toBeVisible();
  expect(commands).toEqual([commands[0], commands[0], commands[0]]);
});

it.each([
  { reason: 'attempt_limit', message: 'Использованы оба разрешённых повтора.' },
  {
    reason: 'configuration_changed',
    message: 'Профиль модели или настройки обработки изменились.',
  },
  { reason: 'execution_active', message: 'Предыдущая обработка ещё завершает сохранение.' },
  { reason: 'permission_denied', message: 'У вас нет права продолжать анализ в этой задаче.' },
] as const)(
  'uses the server decision $reason without offering a new attempt',
  async ({ reason, message }) => {
    server.use(
      http.get(`${root}/retry`, () =>
        HttpResponse.json({ ...retryAvailable, eligible: false, attempts_used: 2, reason }),
      ),
    );
    show();
    expect(await screen.findByText(new RegExp(message, 'u'))).toBeVisible();
    expect(screen.queryByRole('button', { name: /Продолжить анализ/ })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Обновить условия повтора' })).toBeEnabled();
  },
);

it('discards a stale request count and asks to refresh before a new retry', async () => {
  server.use(
    http.post(`${root}/retry`, () =>
      HttpResponse.json({ code: 'expected_requests_changed' }, { status: 409 }),
    ),
  );
  show();
  await userEvent.click(await screen.findByRole('button', { name: action }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Число запросов анализа изменилось');
  expect(screen.queryByRole('button', { name: verify })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: action })).not.toBeInTheDocument();
  expect(await screen.findByRole('button', { name: 'Обновить условия повтора' })).toBeEnabled();
  expect(sessionStore.get(`extraction-retry:${retryTaskId}:${failedExtraction.id}`)).toBeNull();
});

it('explains a definitive unsupported response without retaining an uncertain command or suggesting another attempt', async () => {
  server.use(
    http.post(`${root}/retry`, () =>
      HttpResponse.json(
        { code: 'unsupported', message: 'raw provider rejection' },
        { status: 400 },
      ),
    ),
  );
  const user = userEvent.setup();
  show();
  await user.click(await screen.findByRole('button', { name: action }));
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Провайдер не поддерживает выбранный формат',
  );
  expect(screen.queryByRole('button', { name: verify })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /Продолжить анализ/ })).not.toBeInTheDocument();
  expect(screen.queryByText('raw provider rejection')).not.toBeInTheDocument();
  expect(sessionStore.get(`extraction-retry:${retryTaskId}:${failedExtraction.id}`)).toBeNull();
});

it.each([
  { field: 'run_id', value: fixtureId('wrong-run') },
  { field: 'operation_id', value: fixtureId('wrong-operation') },
  { field: 'expected_requests', value: 13 },
])(
  'keeps a mismatched receipt $field uncertain instead of confirming it',
  async ({ field, value }) => {
    server.use(
      http.post(`${root}/retry`, async ({ request }) => {
        const result = receipt(extractionRetrySchema.parse(await request.json()));
        return HttpResponse.json({ ...result, [field]: value }, { status: 202 });
      }),
    );
    show();
    await userEvent.click(await screen.findByRole('button', { name: action }));
    expect(await screen.findByRole('button', { name: verify })).toBeEnabled();
    expect(screen.queryByText(/Команда повтора №1 принята/)).not.toBeInTheDocument();
  },
);

function StatusObserver({ id, label }: { id: string; label: string }) {
  const query = useExtractionStatus(id);
  return (
    <p>
      {label}: {query.data?.status ?? 'loading'}
    </p>
  );
}

it('applies a delayed receipt to the original task while the selected task and run remain unchanged', async () => {
  const otherRun = { ...failedExtraction, id: fixtureId('other-failed-run') };
  const otherRoot = `/api/tasks/${otherRetryTaskId}/extractions/${otherRun.id}`;
  let release: (() => void) | undefined;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  let status: ExtractionSummary['status'] = 'failed';
  let posted = false;
  server.use(
    http.get(`${root}/status`, () => HttpResponse.json({ ...failedExtraction, status })),
    http.get(`${otherRoot}/status`, () => HttpResponse.json(otherRun)),
    http.get(`${otherRoot}/retry`, () =>
      HttpResponse.json({ ...retryAvailable, eligible: false, reason: 'attempt_limit' }),
    ),
    http.post(`${root}/retry`, async ({ request }) => {
      const command = extractionRetrySchema.parse(await request.json());
      posted = true;
      await gate;
      status = 'running';
      return HttpResponse.json(receipt(command), { status: 202 });
    }),
  );
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const tree = (selected: boolean) => (
    <QueryClientProvider client={client}>
      <TaskContext.Provider value={createTaskScope(retryTaskId)}>
        <StatusObserver id={failedExtraction.id} label="Первый анализ" />
      </TaskContext.Provider>
      <TaskContext.Provider value={createTaskScope(otherRetryTaskId)}>
        <StatusObserver id={otherRun.id} label="Второй анализ" />
      </TaskContext.Provider>
      <TaskContext.Provider value={createTaskScope(selected ? otherRetryTaskId : retryTaskId)}>
        <ExtractionRetry
          run={selected ? otherRun : failedExtraction}
          runId={selected ? otherRun.id : failedExtraction.id}
        />
      </TaskContext.Provider>
    </QueryClientProvider>
  );
  const view = render(tree(false));
  await screen.findByText('Первый анализ: failed');
  await userEvent.click(await screen.findByRole('button', { name: action }));
  await waitFor(() => expect(posted).toBe(true));
  view.rerender(tree(true));
  await screen.findByText(/Использованы оба разрешённых повтора/);
  release!();
  expect(await screen.findByText('Первый анализ: running')).toBeVisible();
  expect(screen.getByText('Второй анализ: failed')).toBeVisible();
  expect(screen.queryByText(/Команда повтора №1 принята/)).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: verify })).not.toBeInTheDocument();
});
