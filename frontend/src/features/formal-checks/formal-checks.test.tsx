import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter, useLocation } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { createTaskScope, TaskContext } from '../../shared/api/scope/task-context';
import { sessionStore } from '../../shared/storage/session-storage';
import {
  formalDiscussion,
  formalEvidence,
  formalJournal,
  formalRows,
  formalRun,
  formalRunId,
  formalSource,
  formalTaskId,
  manualCoverage,
  nextFormalSource,
  protocolCheck,
  riskVerification,
} from '../../shared/api/resources/formal-check-test-fixtures';
import { FormalChecksPage } from './formal-checks-page';

const api = '/api/tasks/:task/architecture-checks';
const server = setupServer(
  http.get('/api/tasks/:task/diagram-sources', () =>
    HttpResponse.json([
      { source: nextFormalSource, label: 'Черновик №3' },
      { source: formalSource, label: 'Черновик №2' },
    ]),
  ),
  http.get(`${api}/runs`, () => HttpResponse.json([formalRun])),
  http.get(`${api}/runs/:run`, () => HttpResponse.json(formalRun)),
  http.post(`${api}/journal`, () => HttpResponse.json(formalJournal)),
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
  sessionStore.clear();
});
afterAll(() => server.close());

function Address() {
  return <output aria-label="Адрес">{useLocation().search}</output>;
}
function show(
  extra: Record<string, string | null> = {},
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
  taskId = formalTaskId,
) {
  const search = new URLSearchParams({ snapshot: JSON.stringify(formalSource) });
  Object.entries(extra).forEach(([key, value]) => {
    if (value === null) search.delete(key);
    else search.set(key, value);
  });
  return render(
    <QueryClientProvider client={client}>
      <TaskContext value={createTaskScope(taskId)}>
        <MemoryRouter initialEntries={[`/checks?${search.toString()}`]}>
          <FormalChecksPage />
          <Address />
        </MemoryRouter>
      </TaskContext>
    </QueryClientProvider>,
  );
}

it('opens the complete journal including passed, not applicable and not checked results with independent filters', async () => {
  show();
  expect(await screen.findByRole('heading', { name: 'Проверка выбранной редакции' })).toBeVisible();
  expect(screen.getByText(/Независимое смысловое ревью не проводилось/)).toBeVisible();
  expect(
    screen.getByRole('region', { name: 'Полный журнал формальных проверок' }),
  ).not.toBeVisible();
  await userEvent.click(screen.getByText('Полный журнал проверок (4)'));
  const journal = screen.getByRole('region', { name: 'Полный журнал формальных проверок' });
  expect(within(journal).getAllByRole('row')).toHaveLength(5);
  for (const label of ['Пройдено', 'Нарушение', 'Не применимо', 'Не проверено'])
    expect(within(journal).getByText(label)).toBeVisible();
  await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Результат' }), 'passed');
  expect(within(journal).getAllByRole('row')).toHaveLength(2);
  expect(
    new URLSearchParams(screen.getByRole('status', { name: 'Адрес' }).textContent).get('journal'),
  ).toBe('1');
  expect(
    new URLSearchParams(screen.getByRole('status', { name: 'Адрес' }).textContent).get('outcome'),
  ).toBe('passed');
  expect(within(journal).getByText('Уникальность объектов и существование ссылок')).toBeVisible();
  await userEvent.selectOptions(
    screen.getByRole('combobox', { name: 'Область проверки' }),
    'declared_rule',
  );
  expect(screen.getByText('Нет результатов по выбранным фильтрам.')).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: /1.*Пройдено/ }));
  expect(screen.getByRole('combobox', { name: 'Область проверки' })).toHaveValue('all');
  expect(
    within(screen.getByRole('region', { name: 'Полный журнал формальных проверок' })).getByText(
      'Уникальность объектов и существование ссылок',
    ),
  ).toBeVisible();
});

it('keeps violation subjects, source and discussion pinned to the evaluated historical run', async () => {
  const commands: unknown[] = [];
  const stale = {
    ...protocolCheck,
    freshness: 'stale',
    fix_context: {
      ...protocolCheck.fix_context,
      eligible: false,
      blocked_reason: 'Основание проверки устарело.',
    },
  };
  server.use(
    http.post(`${api}/journal`, () =>
      HttpResponse.json({
        ...formalJournal,
        source: nextFormalSource,
        model_digest: nextFormalSource.digest,
        latest_run: null,
        results: [stale],
        summary: { ...formalJournal.summary, stale: 1 },
      }),
    ),
    http.post('/api/tasks/:task/discussions', async ({ request }) => {
      commands.push(await request.json());
      return HttpResponse.json({
        id: formalDiscussion.chat_id,
        task_id: formalTaskId,
        title: 'Обсуждение формальной проверки',
        created_at: '2026-12-11T14:00:00Z',
      });
    }),
  );
  show({ snapshot: JSON.stringify(nextFormalSource), check: protocolCheck.id });
  const dialog = await screen.findByRole('dialog', { name: protocolCheck.title });
  expect(within(dialog).getByText('Основание устарело')).toBeVisible();
  expect(within(dialog).getByRole('button', { name: 'Подготовить исправление' })).toBeDisabled();
  expect(
    within(dialog).getByRole('link', { name: 'Вызов справочника' }).getAttribute('href'),
  ).toContain(encodeURIComponent(JSON.stringify(formalSource)));
  expect(
    within(dialog).getByRole('link', { name: 'Открыть источник · Учебный BRD · строки 4–5' }),
  ).toHaveAttribute(
    'href',
    `/tasks/${formalTaskId}/documents?version=${formalEvidence.pin.version_id}`,
  );
  expect(within(dialog).getByText(`Проверка: ${protocolCheck.id}`)).not.toBeVisible();
  await userEvent.click(within(dialog).getByRole('button', { name: 'Обсудить проверку' }));
  await waitFor(() => expect(commands).toHaveLength(1));
  expect(commands).toEqual([
    expect.objectContaining({
      subject: {
        kind: 'architecture_check',
        source: formalSource,
        run_id: formalRunId,
        check_id: protocolCheck.id,
      },
    }),
  ]);
});

it('requires exact manual scope, a source and explicit confirmation while preserving the open risk and formal violation', async () => {
  const commands: Record<string, unknown>[] = [];
  let saved = false;
  server.use(
    http.post(`${api}/journal`, () =>
      HttpResponse.json(
        saved
          ? {
              ...formalJournal,
              manual_coverage: [manualCoverage],
              requirements: formalJournal.requirements.map((requirement) => ({
                ...requirement,
                coverage_status: 'human_confirmed',
              })),
            }
          : formalJournal,
      ),
    ),
    http.post(`${api}/manual-coverage`, async ({ request }) => {
      const body = (await request.json()) as Record<string, unknown>;
      commands.push(body);
      saved = true;
      return HttpResponse.json({ ...manualCoverage, operation_id: body['operation_id'] });
    }),
  );
  show();
  await userEvent.click(await screen.findByRole('button', { name: 'Указать ручное покрытие' }));
  const dialog = screen.getByRole('dialog', { name: 'Ручное покрытие требования' });
  const save = within(dialog).getByRole('button', { name: 'Сохранить ручное покрытие' });
  expect(save).toBeDisabled();
  await userEvent.type(
    within(dialog).getByRole('textbox', { name: 'Основание подтверждения' }),
    manualCoverage.basis,
  );
  await userEvent.click(
    within(dialog).getByRole('checkbox', { name: /Связь · Получение сводки за выбранную дату/ }),
  );
  await userEvent.click(within(dialog).getByRole('checkbox', { name: /учебный-brd.md/ }));
  expect(save).toBeDisabled();
  await userEvent.click(within(dialog).getByRole('checkbox', { name: /Подтверждаю покрытие/ }));
  await userEvent.click(save);
  await within(dialog).findByText(/Ручное покрытие сохранено · Архитектор ручной проверки/);
  expect(commands).toEqual([
    expect.objectContaining({
      source: formalSource,
      requirement: { id: formalJournal.requirements[0]!.id, revision: 2 },
      subjects: [{ kind: 'relationship', id: manualCoverage.subjects[0]!.id, revision: 4 }],
      source_ids: [formalEvidence.pin.id],
      basis: manualCoverage.basis,
      confirm_coverage: true,
    }),
  ]);
  expect(commands[0]).not.toHaveProperty('actor_id');
  expect(commands[0]).not.toHaveProperty('actor_name');
  await userEvent.click(within(dialog).getByRole('button', { name: 'Закрыть покрытие' }));
  expect(screen.getByText('В принятом анализе: Открыт')).toBeVisible();
  expect(screen.getByRole('heading', { name: protocolCheck.title })).toBeVisible();
  expect(screen.getAllByText('Подтверждено человеком')).toHaveLength(2);
});

it('replays an uncertain run command with its original operation and snapshot after the selected source changes', async () => {
  const commands: Record<string, unknown>[] = [];
  server.use(
    http.post(`${api}/journal`, async ({ request }) => {
      const selection = (await request.json()) as { source: typeof formalSource };
      return HttpResponse.json({
        ...formalJournal,
        source: selection.source,
        model_digest: selection.source.digest,
      });
    }),
    http.post(`${api}/runs`, async ({ request }) => {
      const body = (await request.json()) as Record<string, unknown>;
      commands.push(body);
      return commands.length === 1
        ? HttpResponse.error()
        : HttpResponse.json(
            {
              operation_id: body['operation_id'],
              run_id: formalRunId,
              source: formalSource,
              model_digest: formalSource.digest,
              created_at: '2026-12-11T14:00:00Z',
            },
            { status: 202 },
          );
    }),
  );
  show();
  await userEvent.click(
    await screen.findByRole('button', { name: 'Повторить формальные проверки' }),
  );
  await screen.findByRole('button', { name: 'Проверить / повторить команду' });
  await userEvent.selectOptions(
    screen.getByRole('combobox', { name: 'Редакция проверки' }),
    JSON.stringify({ digest: nextFormalSource.digest, kind: 'draft', version: 3 }),
  );
  await userEvent.click(
    await screen.findByRole('button', { name: 'Проверить / повторить команду' }),
  );
  await waitFor(() => expect(commands).toHaveLength(2));
  expect(commands[1]).toEqual(commands[0]);
  expect(commands[0]).toMatchObject({ source: formalSource });
});

it('does not replace an unavailable snapshot or a foreign-task journal with current results', async () => {
  server.use(
    http.post(`${api}/journal`, () =>
      HttpResponse.json({ ...formalJournal, task_id: '10000000-0000-4000-8000-000000000099' }),
    ),
  );
  show();
  expect(await screen.findByRole('alert')).toHaveTextContent('Журнал относится к другой задаче');
  expect(
    screen.queryByRole('heading', { name: 'Проверка выбранной редакции' }),
  ).not.toBeInTheDocument();
});

it('keeps a historical run selected when newer results exist for the same snapshot', async () => {
  const newer = {
    ...formalRun,
    id: '10000000-0000-4000-8000-000000000098',
    results: [{ ...formalRows[0]!, title: 'Новый результат, который не подменяет историю' }],
  };
  server.use(
    http.get(`${api}/runs`, () => HttpResponse.json([newer, formalRun])),
    http.post(`${api}/journal`, async ({ request }) => {
      expect(await request.json()).toMatchObject({ source: formalSource, run_id: formalRunId });
      return HttpResponse.json({ ...formalJournal, selected_run: formalRun, latest_run: newer });
    }),
  );
  show({ checkRun: formalRunId, journal: '1' });
  const journal = await screen.findByRole('region', { name: 'Полный журнал формальных проверок' });
  expect(
    within(journal).getByRole('button', { name: 'Уникальность объектов и существование ссылок' }),
  ).toBeVisible();
  expect(
    within(journal).queryByText('Новый результат, который не подменяет историю'),
  ).not.toBeInTheDocument();
});

it('shows stale manual evidence separately from an open risk and preserves the saved actor and evaluated revision', async () => {
  server.use(
    http.post(`${api}/journal`, () =>
      HttpResponse.json({
        ...formalJournal,
        source: nextFormalSource,
        model_digest: nextFormalSource.digest,
        requirements: formalJournal.requirements.map((requirement) => ({
          ...requirement,
          coverage_status: 'stale',
        })),
        manual_coverage: [{ ...manualCoverage, freshness: 'stale' }],
      }),
    ),
  );
  show({ snapshot: JSON.stringify(nextFormalSource) });
  const evidence = await screen.findByRole('region', { name: 'Сохранённое решение человека' });
  expect(within(evidence).getByText('Подтверждено человеком')).toBeVisible();
  expect(within(evidence).getByText('Основание устарело')).toBeVisible();
  expect(within(evidence).getByText('Редакция покрытого требования: 2')).toBeVisible();
  expect(
    within(evidence).getByRole('link', { name: /Получение сводки за выбранную дату · редакция 4/ }),
  ).toBeVisible();
  expect(within(evidence).getByText(/Архитектор ручной проверки.*Черновик №2/)).toBeVisible();
  expect(screen.getByText('В принятом анализе: Открыт')).toBeVisible();
  expect(screen.getByRole('heading', { name: protocolCheck.title })).toBeVisible();
});

it('keeps an empty task actionable without inventing check results', async () => {
  server.use(
    http.get('/api/tasks/:task/diagram-sources', () => HttpResponse.json([])),
    http.get(`${api}/runs`, () => HttpResponse.json([])),
  );
  show({ snapshot: null });
  expect(await screen.findByRole('heading', { name: 'Проверки ожидают модели' })).toBeVisible();
  expect(screen.getByRole('link', { name: 'Открыть предложения' })).toHaveAttribute(
    'href',
    `/tasks/${formalTaskId}/proposals`,
  );
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  expect(
    screen.queryByRole('heading', { name: 'Проверка выбранной редакции' }),
  ).not.toBeInTheDocument();
});

it('distinguishes an unfinished run from completed results and leaves semantic review unperformed', async () => {
  const queued = { ...formalRun, status: 'queued', completed_at: null, results: [] };
  server.use(
    http.post(`${api}/journal`, () =>
      HttpResponse.json({
        ...formalJournal,
        latest_run: queued,
        results: [],
        summary: {
          passed: 0,
          violations: 0,
          not_applicable: 0,
          not_checked: 0,
          stale: 0,
          needs_manual: 1,
          blocking: 0,
        },
      }),
    ),
  );
  show();
  expect(await screen.findByText(/Запуск сохранён. Ожидаем результаты/)).toHaveAttribute(
    'role',
    'status',
  );
  expect(screen.getByRole('button', { name: 'Проверка ожидает выполнения' })).toBeDisabled();
  expect(screen.getByText(/Независимое смысловое ревью не проводилось/)).toBeVisible();
});

it('keeps decisions for removed requirements and risks visible in a separate archive on their original pins', async () => {
  server.use(
    http.post(`${api}/journal`, () =>
      HttpResponse.json({
        ...formalJournal,
        source: nextFormalSource,
        model_digest: nextFormalSource.digest,
        requirements: [],
        risks: [],
        manual_coverage: [{ ...manualCoverage, freshness: 'stale' }],
        risk_verifications: [
          { ...riskVerification, evidence: { ...riskVerification.evidence, freshness: 'stale' } },
        ],
      }),
    ),
  );
  show({ snapshot: JSON.stringify(nextFormalSource) });
  const archive = await screen.findByRole('region', { name: 'Архив ручных решений' });
  expect(
    within(archive).getAllByRole('region', { name: 'Сохранённое решение человека' }),
  ).toHaveLength(2);
  expect(within(archive).getByText('Подтверждено человеком')).toBeVisible();
  expect(within(archive).getByText('Проверено человеком')).toBeVisible();
  expect(within(archive).getAllByText('Основание устарело')).toHaveLength(2);
  expect(within(archive).getByText(/Архитектор ручной проверки/)).toBeVisible();
  expect(within(archive).getByText(/Архитектор проверки допущения/)).toBeVisible();
  for (const link of within(archive).getAllByRole('link', { name: 'Открыть редакцию решения' })) {
    expect(
      JSON.parse(
        new URL(link.getAttribute('href')!, 'http://localhost').searchParams.get('snapshot')!,
      ) as unknown,
    ).toEqual(formalSource);
  }
  expect(screen.queryByRole('button', { name: 'Указать ручное покрытие' })).not.toBeInTheDocument();
  expect(
    screen.queryByRole('button', { name: 'Проверить допущение по протоколу' }),
  ).not.toBeInTheDocument();
});

it('shows a changed-plan warning without inventing origin rows for newly applicable checks', async () => {
  server.use(
    http.post(`${api}/journal`, () =>
      HttpResponse.json({
        ...formalJournal,
        run_required: true,
        latest_run: null,
        results: [formalRows[0]!],
      }),
    ),
  );
  show();
  expect(
    await screen.findByText(
      'Полный результат для плана этой редакции ещё не получен. Запустите формальные проверки.',
    ),
  ).toHaveAttribute('role', 'status');
  expect(screen.getByRole('button', { name: 'Запустить формальные проверки' })).toBeEnabled();
  await userEvent.click(screen.getByText('Полный журнал проверок (1)'));
  const journal = screen.getByRole('region', { name: 'Полный журнал формальных проверок' });
  expect(within(journal).getAllByRole('row')).toHaveLength(2);
  expect(within(journal).getByText('Пройдено')).toBeVisible();
});
