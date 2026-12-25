import { emptyChecks, fixtureId } from '../../shared/api/resources/test-network-fixtures';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { MemoryRouter } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { TaskContext, createTaskScope, legacyTaskScope } from '../../shared/api/scope/task-context';
import { overviewKey, type TaskOverviewData } from '../../shared/api/resources/overview';
import { TaskOverview } from './task-overview';

const runId = fixtureId('overview-run');
const secondRunId = fixtureId('overview-second-run');
const questionId = fixtureId('overview-question');
const taskId = fixtureId('task');
const question = {
  id: questionId,
  revision: 2,
  text: 'Как долго хранить отчёты?',
  basis: 'В BRD не определён срок хранения.',
  dependent_decision: 'Выбор политики хранения данных.',
  blocking: true,
  requirement_ids: [fixtureId('overview-requirement')],
  requirements: [
    { id: fixtureId('overview-requirement'), text: 'Система сохраняет сформированные отчёты.' },
  ],
  href: `/requirements?run=${runId}&question=${questionId}`,
};

function overviewFixture(id = runId): TaskOverviewData {
  const selectedQuestion = { ...question, href: `/requirements?run=${id}&question=${questionId}` };
  const analysis = {
    id,
    status: 'waiting_input' as const,
    created_at: '2026-12-07T11:20:00Z',
    cycle: 3,
    model: 'local-architect',
    href: `/requirements?run=${id}`,
  };
  return {
    project: { id: fixtureId('project'), title: 'Витрина данных' },
    task: { id: taskId, title: 'Архитектура хранения отчётов' },
    documents_count: 1,
    analyses: {
      items: [
        { ...analysis, id: runId, href: `/requirements?run=${runId}` },
        {
          ...analysis,
          id: secondRunId,
          href: `/requirements?run=${secondRunId}`,
          created_at: '2026-12-06T09:00:00Z',
        },
      ],
      has_more: false,
    },
    selected_analysis: {
      ...analysis,
      resume_version: 2,
      resume_pending: false,
      analysis_scope: 'Хранение отчётов и сроки удаления',
      blocking_questions_count: 1,
      open_risks_count: 0,
      coverage_complete: true,
      requirements_count: 8,
      open_questions_count: 1,
      questions_count: 4,
    },
    architecture: null,
    metrics: [
      { kind: 'requirements', count: 8, expected_count: null, href: `/requirements?run=${id}` },
      {
        kind: 'questions',
        count: 1,
        expected_count: null,
        href: `/requirements?run=${id}&tab=clarifications&questions=open`,
      },
      { kind: 'views', count: 0, expected_count: null, href: `/model?run=${id}` },
      { kind: 'artifacts', count: 0, expected_count: 7, href: `/?run=${id}#overview-artifacts` },
    ],
    questions: [selectedQuestion],
    next_action: {
      kind: 'answer_question',
      href: selectedQuestion.href,
      question_id: question.id,
      question: selectedQuestion,
    },
    links: {
      questions: `/requirements?run=${id}&tab=clarifications&questions=open`,
      analysis: analysis.href,
      architecture: `/model?run=${id}`,
      documents: '/documents',
    },
  };
}

const server = setupServer(
  http.get('/api/tasks/:task/architecture-checks/runs', () => HttpResponse.json(emptyChecks)),
  http.get('/api/tasks/:id/overview', () => HttpResponse.json(overviewFixture())),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterAll(() => server.close());
afterEach(() => server.resetHandlers());

function show(path = '/', scope = legacyTaskScope) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <TaskContext value={scope}>
        <MemoryRouter initialEntries={[path]}>
          <TaskOverview />
        </MemoryRouter>
      </TaskContext>
    </QueryClientProvider>,
  );
  return client;
}

it('shows the actual task, a concrete requirement, and four links to its saved data', async () => {
  show();
  expect(
    await screen.findByRole('heading', { name: 'Архитектура хранения отчётов' }),
  ).toBeVisible();
  expect(screen.getByText('Система сохраняет сформированные отчёты.')).toBeVisible();
  expect(screen.getByText('Хранение отчётов и сроки удаления')).toBeVisible();
  expect(screen.getByRole('link', { name: 'Ответить на вопрос' })).toHaveAttribute(
    'href',
    question.href,
  );
  expect(screen.getAllByText(question.text)).toHaveLength(1);
  expect(screen.getByText('Нужен ответ архитектора')).toBeVisible();
  const metrics = within(screen.getByRole('navigation', { name: 'Показатели задачи' }));
  expect(metrics.getAllByRole('link')).toHaveLength(4);
  expect(metrics.getByRole('link', { name: /8\s*требований в реестре/ })).toHaveAttribute(
    'href',
    `/requirements?run=${runId}`,
  );
  expect(metrics.getByRole('link', { name: /1\s*открытый вопрос/ })).toHaveAttribute(
    'href',
    `/requirements?run=${runId}&tab=clarifications&questions=open`,
  );
  expect(metrics.getByRole('link', { name: /0\s*схем в модели/ })).toHaveAttribute(
    'href',
    `/model?run=${runId}`,
  );
  expect(metrics.getByRole('link', { name: /7\s*видов артефактов/ })).toHaveAttribute(
    'href',
    `/?run=${runId}#overview-artifacts`,
  );
  expect(metrics.queryByText(/согласован/)).not.toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Все вопросы (4)' })).toHaveAttribute(
    'href',
    `/questions?run=${runId}&questions=all`,
  );
});

it('loads the requested analysis and keeps the selected run in navigation after changing it', async () => {
  const requested: (string | null)[] = [];
  server.use(
    http.get('/api/tasks/:id/overview', ({ request }) => {
      const id = new URL(request.url).searchParams.get('run_id');
      requested.push(id);
      return HttpResponse.json(overviewFixture(id ?? runId));
    }),
  );
  show(`/?run=${runId}`);
  const picker = await screen.findByRole('combobox', { name: 'Выбранный анализ' });
  expect(picker).toHaveValue(runId);
  await userEvent.selectOptions(picker, secondRunId);
  await waitFor(() => expect(requested).toEqual([runId, secondRunId]));
  expect(await screen.findByRole('link', { name: /8\s*требований в реестре/ })).toHaveAttribute(
    'href',
    `/requirements?run=${secondRunId}`,
  );
  expect(screen.getByRole('link', { name: 'Ответить на вопрос' })).toHaveAttribute(
    'href',
    `/requirements?run=${secondRunId}&question=${questionId}`,
  );
});

it('loads a blocker outside the two displayed questions into the architect card', async () => {
  const data = overviewFixture();
  data.questions = [
    {
      ...question,
      id: fixtureId('overview-recent-one'),
      text: 'Кто получатель отчёта?',
      blocking: false,
      href: `/requirements?run=${runId}&question=${fixtureId('overview-recent-one')}`,
    },
    {
      ...question,
      id: fixtureId('overview-recent-two'),
      text: 'Кто владеет архивом?',
      blocking: false,
      href: `/requirements?run=${runId}&question=${fixtureId('overview-recent-two')}`,
    },
  ];
  server.use(http.get('/api/tasks/:id/overview', () => HttpResponse.json(data)));
  show();
  expect(await screen.findByRole('heading', { name: question.text })).toBeVisible();
  expect(screen.getByRole('link', { name: 'Ответить на вопрос' })).toHaveAttribute(
    'href',
    question.href,
  );
  expect(screen.getByText('Система сохраняет сформированные отчёты.')).toBeVisible();
  const attention = screen.getByRole('region', { name: 'Требует внимания' });
  expect(within(attention).getByRole('link', { name: /Кто получатель отчёта/ })).toBeVisible();
  expect(within(attention).getByRole('link', { name: /Кто владеет архивом/ })).toBeVisible();
});

it('keeps the first requirement visible and expands the other linked requirements on request', async () => {
  const data = overviewFixture();
  data.next_action.question = {
    ...question,
    requirements: [
      ...question.requirements,
      {
        id: fixtureId('overview-other-requirement'),
        text: '| FR-08 | Архивировать отчёты без изменения исходных данных. |',
      },
    ],
  };
  server.use(http.get('/api/tasks/:id/overview', () => HttpResponse.json(data)));
  show();
  expect(await screen.findByText('Система сохраняет сформированные отчёты.')).toBeVisible();
  const additional = screen.getByText('FR-08: Архивировать отчёты без изменения исходных данных.');
  expect(additional).not.toBeVisible();
  await userEvent.click(screen.getByText('Ещё связанных требований: 1'));
  expect(additional).toBeVisible();
});

it('offers real BRD upload for an empty task and does not invent analysis results', async () => {
  const data = overviewFixture();
  data.analyses.items = [];
  data.documents_count = 0;
  data.selected_analysis = null;
  data.questions = [];
  data.metrics = data.metrics.map((metric) => ({ ...metric, count: 0 }));
  data.next_action = {
    kind: 'upload_documents',
    href: '/documents',
    question_id: null,
    question: null,
  };
  server.use(http.get('/api/tasks/:id/overview', () => HttpResponse.json(data)));
  show();
  expect(await screen.findByRole('link', { name: 'Загрузить BRD' })).toHaveAttribute(
    'href',
    '/documents',
  );
  expect(screen.queryByRole('combobox', { name: 'Выбранный анализ' })).not.toBeInTheDocument();
  expect(screen.getByText(/Сохранённой архитектурной модели пока нет/)).toBeVisible();
  expect(
    screen.queryByRole('list', { name: 'Состав итогового комплекта' }),
  ).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('link', { name: 'Посмотреть артефакты' }));
  expect(
    await screen.findByRole('heading', { level: 1, name: 'Итоговые артефакты' }),
  ).toBeVisible();
  expect(screen.queryByRole('heading', { name: 'Обзор проектирования' })).not.toBeInTheDocument();
  expect(
    within(screen.getByRole('list', { name: 'Состав итогового комплекта' })).getAllByRole(
      'listitem',
    ),
  ).toHaveLength(7);
});

it.each(['failed', 'queued', 'waiting_input'] as const)(
  'keeps a %s analysis with zero questions unfinished in the design progress',
  async (status) => {
    const data = overviewFixture();
    if (!data.selected_analysis) throw new Error('Fixture must have an analysis');
    data.selected_analysis.status = status;
    data.selected_analysis.open_questions_count = 0;
    data.selected_analysis.blocking_questions_count = 0;
    data.questions = [];
    data.next_action = {
      kind: 'view_analysis',
      href: `/requirements?run=${runId}`,
      question_id: null,
      question: null,
    };
    server.use(
      http.get('/api/tasks/:id/overview', () => HttpResponse.json(data)),
      http.get('/api/extractions/' + runId, () => new HttpResponse(null, { status: 503 })),
    );
    show();
    if (status === 'failed') {
      const recovery = await screen.findByRole('link', {
        name: /Не удалось обновить сведения об анализе/,
      });
      expect(recovery).toHaveAttribute('href', data.selected_analysis.href);
    }
    const progress = await screen.findByRole('region', { name: 'Ход проектирования' });
    const clarification = within(progress).getByRole('link', { name: /Уточнить требования/ });
    expect(within(clarification).getByText('Не завершено')).toBeVisible();
    expect(within(progress).queryByText('Анализ выполнен')).not.toBeInTheDocument();
  },
);

it('does not mark clarification complete while a mandatory conflict remains', async () => {
  const data = overviewFixture();
  if (!data.selected_analysis) throw new Error('Fixture must have an analysis');
  data.selected_analysis.status = 'completed';
  data.selected_analysis.open_questions_count = 0;
  data.selected_analysis.blocking_questions_count = 1;
  data.questions = [];
  data.next_action = {
    kind: 'view_analysis',
    href: `/requirements?run=${runId}`,
    question_id: null,
    question: null,
  };
  server.use(http.get('/api/tasks/:id/overview', () => HttpResponse.json(data)));
  show();
  const progress = await screen.findByRole('region', { name: 'Ход проектирования' });
  const clarification = within(progress).getByRole('link', { name: /Уточнить требования/ });
  expect(within(clarification).getByText('Не завершено')).toBeVisible();
  expect(within(clarification).getByText(/Блокирующих условий: 1/)).toBeVisible();
});

it.each([true, false])(
  'counts only diagrams matching the selected requirements (match %s)',
  async (matches) => {
    const data = overviewFixture();
    if (!data.selected_analysis) throw new Error('Missing fixture analysis');
    Object.assign(data.selected_analysis, {
      status: 'completed',
      open_questions_count: 0,
      blocking_questions_count: 0,
    });
    data.questions = [];
    data.next_action = {
      kind: 'view_architecture',
      href: '/model',
      question_id: null,
      question: null,
    };
    data.architecture = {
      draft_version: 3,
      last_valid_version: 3,
      valid: true,
      analysis_id: matches ? runId : secondRunId,
      cycle: 1,
      selected_analysis_matches: matches,
      views_count: 1,
      has_more_views: false,
      ready_artifacts_count: 0,
      expected_artifacts_count: 7,
      views: [
        { id: fixtureId('view'), name: 'Карточка зала', kind: 'data_flow', href: '/model?draft=3' },
      ],
      available_artifacts: [],
    };
    server.use(
      http.get('/api/tasks/:id/overview', () => HttpResponse.json(data)),
      http.get('/api/tasks/:id/proposals', () => HttpResponse.json([])),
    );
    show();
    const progress = within(await screen.findByRole('region', { name: 'Ход проектирования' }));
    expect(progress.getByText(matches ? '4 из 4' : '3 из 4')).toBeVisible();
    if (matches) {
      expect(progress.getByText(/Черновик со схемами готов к просмотру/)).toBeVisible();
      expect(progress.getByText(/Согласование проходит вне приложения/)).toBeVisible();
    } else {
      expect(progress.queryByText(/Черновик со схемами готов/)).not.toBeInTheDocument();
    }
    expect(progress.getByRole('link', { name: /Спроектировать архитектуру/ })).toHaveTextContent(
      matches ? 'Схемы готовы' : 'Другая версия',
    );
    expect(progress.queryByText('Недоступно')).not.toBeInTheDocument();
    expect(progress.getByRole('link', { name: 'Открыть итоговые артефакты' })).toHaveAttribute(
      'href',
      '/artifacts',
    );
  },
);

it('marks clarification complete only for a completed analysis without open questions or blockers', async () => {
  const data = overviewFixture();
  if (!data.selected_analysis) throw new Error('Fixture must have an analysis');
  data.selected_analysis.status = 'completed';
  data.selected_analysis.open_questions_count = 0;
  data.selected_analysis.blocking_questions_count = 0;
  data.questions = [];
  data.next_action = {
    kind: 'view_analysis',
    href: `/requirements?run=${runId}`,
    question_id: null,
    question: null,
  };
  server.use(http.get('/api/tasks/:id/overview', () => HttpResponse.json(data)));
  show();
  const progress = await screen.findByRole('region', { name: 'Ход проектирования' });
  const clarification = within(progress).getByRole('link', { name: /Уточнить требования/ });
  expect(within(clarification).getByText('Нет открытых вопросов')).toBeVisible();
  expect(within(progress).getByText('Анализ выполнен')).toBeVisible();
});

it('shows uploaded documents for a read-only task without offering upload or analysis commands', async () => {
  const data = overviewFixture();
  data.selected_analysis = null;
  data.analyses.items = [];
  data.questions = [];
  data.next_action = {
    kind: 'view_documents',
    href: '/documents',
    question_id: null,
    question: null,
  };
  server.use(http.get('/api/tasks/:id/overview', () => HttpResponse.json(data)));
  show();
  expect(await screen.findByRole('link', { name: 'К документам' })).toBeVisible();
  expect(screen.queryByRole('link', { name: 'Загрузить BRD' })).not.toBeInTheDocument();
  expect(screen.queryByRole('link', { name: 'Начать анализ' })).not.toBeInTheDocument();
  const progress = screen.getByRole('region', { name: 'Ход проектирования' });
  const documents = within(progress).getByRole('link', { name: /Изучить исходный документ/ });
  expect(within(documents).getByText('Загружен')).toBeVisible();
});

it('separates saved intermediate projections from the seven unfinished final artifacts', async () => {
  const data = overviewFixture();
  data.architecture = {
    draft_version: 5,
    last_valid_version: 4,
    valid: false,
    analysis_id: secondRunId,
    cycle: 2,
    selected_analysis_matches: false,
    views_count: 1,
    has_more_views: false,
    ready_artifacts_count: 0,
    expected_artifacts_count: 7,
    views: [
      {
        id: fixtureId('overview-view'),
        name: 'Контур отчётов',
        kind: 'data_flow',
        href: `/model?draft=5&view=${fixtureId('overview-view')}`,
      },
    ],
    available_artifacts: [
      {
        artifact: 'A-01',
        href: '/api/tasks/task/architecture/analyses/analysis/artifacts/A-01?cycle=2',
      },
    ],
  };
  server.use(http.get('/api/tasks/:id/overview', () => HttpResponse.json(data)));
  const source = { kind: 'draft', version: 4, digest: 'd'.repeat(64) };
  server.use(
    http.get('/api/tasks/:id/diagram-sources', () =>
      HttpResponse.json([{ source, created_at: null, label: 'Снимок 4' }]),
    ),
    http.post('/api/tasks/:id/draft-export/preview', () =>
      HttpResponse.json({
        pin: { task_id: taskId, draft: source, journal_digest: 'c'.repeat(64) },
        available: ['A-01.html', 'A-06.json', 'A-07.html'],
        questions: ['Как хранить данные?'],
        risks: ['Нет оценки нагрузки'],
      }),
    ),
  );
  show('/', createTaskScope(taskId));
  expect(await screen.findByRole('link', { name: 'Контур отчётов' })).toHaveAttribute(
    'href',
    `/tasks/${taskId}/model?draft=5&view=${fixtureId('overview-view')}`,
  );
  const summary = screen.getByRole('region', { name: 'Состояние архитектуры' });
  expect(within(summary).getByText(/Модель использует другую версию требований/)).toBeVisible();
  expect(within(summary).getByText('Черновик №5')).toBeVisible();
  expect(summary).not.toHaveTextContent('цикл анализа');
  expect(screen.queryByRole('combobox', { name: 'Редакция комплекта' })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('link', { name: 'Посмотреть артефакты' }));
  await userEvent.selectOptions(
    await screen.findByRole('combobox', { name: 'Редакция комплекта' }),
    '4',
  );
  expect(await screen.findByRole('button', { name: 'Скачать A-01 · HTML' })).toBeEnabled();
  expect(screen.getByRole('button', { name: 'Скачать ZIP' })).toBeDisabled();
  expect(screen.queryByRole('button', { name: 'Перейти к редакции №5' })).not.toBeInTheDocument();
  expect(screen.getByText('Нет оценки нагрузки')).toBeVisible();
  await userEvent.click(screen.getByText('Исходные записи анализа · JSON'));
  expect(screen.getByRole('link', { name: 'Открыть A-01 (JSON)' })).toHaveAttribute(
    'href',
    '/api/tasks/task/architecture/analyses/analysis/artifacts/A-01?cycle=2',
  );
  expect(screen.getByText('Для просмотра доступны файлы рабочего черновика.')).toBeVisible();
  expect(
    within(screen.getByRole('list', { name: 'Состав итогового комплекта' })).getAllByRole('link'),
  ).toHaveLength(1);
  expect(screen.getByText('Можно открыть 3 из 7 артефактов')).toBeVisible();
  expect(screen.getByText(/каталоги могут быть пустыми/)).toBeVisible();
  expect(screen.getByText('Согласование вне приложения')).toBeVisible();
  expect(screen.getByText(/передайте ZIP на проверку/)).toBeVisible();
  expect(screen.queryByText(/из 7 согласовано/)).not.toBeInTheDocument();
  server.use(
    http.post('/api/tasks/:id/draft-export/A-06.json', () => HttpResponse.json({ title: 'Музей' })),
  );
  await userEvent.click(screen.getByRole('button', { name: /Открыть A-06/ }));
  expect(await screen.findByText(/"Музей"/)).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Закрыть просмотр' }));
  expect(screen.queryByText(/"Музей"/)).not.toBeInTheDocument();
});

it('distinguishes unavailable overview data from empty results and recovers with retry', async () => {
  server.use(
    http.get('/api/tasks/:id/overview', () =>
      HttpResponse.json({ code: 'database_unavailable' }, { status: 503 }),
    ),
  );
  show();
  expect(await screen.findByRole('alert')).toBeVisible();
  expect(screen.queryByRole('navigation', { name: 'Показатели задачи' })).not.toBeInTheDocument();
  expect(
    screen.queryByRole('list', { name: 'Состав итогового комплекта' }),
  ).not.toBeInTheDocument();
  server.use(http.get('/api/tasks/:id/overview', () => HttpResponse.json(overviewFixture())));
  await userEvent.click(screen.getByRole('button', { name: 'Повторить' }));
  expect(await screen.findByRole('link', { name: /1\s*открытый вопрос/ })).toBeVisible();
});

it('retains the last successful overview when a background refresh fails', async () => {
  const client = show();
  expect(await screen.findByRole('link', { name: /1\s*открытый вопрос/ })).toBeVisible();
  server.use(
    http.get('/api/tasks/:id/overview', () =>
      HttpResponse.json({ code: 'database_unavailable' }, { status: 503 }),
    ),
  );
  await act(async () => {
    await client.invalidateQueries({ queryKey: overviewKey });
  });
  expect(
    await screen.findByText('Не удалось обновить обзор. Показаны прежние данные.'),
  ).toBeVisible();
  expect(screen.getByRole('link', { name: /1\s*открытый вопрос/ })).toBeVisible();
  expect(screen.getByRole('heading', { name: 'Архитектура хранения отчётов' })).toBeVisible();
});

it('refreshes the next question and metrics after the task cache is invalidated', async () => {
  const client = show();
  expect(await screen.findByRole('link', { name: /1\s*открытый вопрос/ })).toBeVisible();
  const data = overviewFixture();
  if (!data.selected_analysis) throw new Error('Fixture must have an analysis');
  data.selected_analysis.open_questions_count = 0;
  data.selected_analysis.blocking_questions_count = 0;
  data.questions = [];
  data.metrics = data.metrics.map((metric) =>
    metric.kind === 'questions' ? { ...metric, count: 0 } : metric,
  );
  data.next_action = {
    kind: 'view_analysis',
    href: `/requirements?run=${runId}`,
    question_id: null,
    question: null,
  };
  server.use(http.get('/api/tasks/:id/overview', () => HttpResponse.json(data)));
  await act(async () => {
    await client.invalidateQueries({ queryKey: overviewKey });
  });
  expect(await screen.findByRole('link', { name: /0\s*открытых вопросов/ })).toBeVisible();
  const nextStep = screen.getByRole('region', { name: 'Проверьте выбранный анализ' });
  expect(within(nextStep).getByRole('link', { name: 'Открыть анализ' })).toBeVisible();
  expect(screen.queryByRole('link', { name: 'Ответить на вопрос' })).not.toBeInTheDocument();
});

it('polls a waiting analysis while automatic continuation is pending', async () => {
  const data = overviewFixture();
  if (!data.selected_analysis) throw new Error('Fixture must have an analysis');
  data.selected_analysis.resume_pending = true;
  data.questions = [];
  data.selected_analysis.open_questions_count = 0;
  data.selected_analysis.blocking_questions_count = 0;
  data.next_action = {
    kind: 'view_analysis',
    href: `/requirements?run=${runId}`,
    question_id: null,
    question: null,
  };
  let reads = 0;
  server.use(
    http.get('/api/tasks/:id/overview', () => {
      reads++;
      if (reads > 1 && data.selected_analysis) {
        data.selected_analysis.status = 'running';
        data.selected_analysis.resume_pending = false;
      }
      return HttpResponse.json(data);
    }),
  );
  show();
  expect(
    await screen.findByRole('heading', { name: 'Анализ продолжится автоматически' }),
  ).toBeVisible();
  expect(screen.getByRole('link', { name: 'Открыть ход анализа' })).toHaveAttribute(
    'href',
    `/requirements?run=${runId}`,
  );
  await waitFor(() => expect(reads).toBe(2), { timeout: 3000 });
  expect(await screen.findByRole('heading', { name: 'Проверьте выбранный анализ' })).toBeVisible();
});

it('keeps the outstanding assumption risk actionable after all questions are answered', async () => {
  const overview = overviewFixture();
  if (!overview.selected_analysis) throw new Error('Expected selected analysis');
  overview.selected_analysis.open_risks_count = 1;
  overview.selected_analysis.open_questions_count = 0;
  overview.questions = [];
  server.use(
    http.get('/api/tasks/:task/overview', () => HttpResponse.json(overview)),
    http.get(
      '/api/extractions/' + runId + '/clarifications',
      () => new HttpResponse(null, { status: 503 }),
    ),
  );
  show();
  expect(await screen.findByText('Сверьте актуальный список рисков в вопросах.')).toBeVisible();
  const risk = await screen.findByRole('link', { name: /Открытых рисков допущений: 1/ });
  expect(risk).toHaveAttribute('href', `/questions?run=${runId}&tab=risks`);
});

it('keeps the blocking question visible while the run is waiting with a pending resume', async () => {
  const data = overviewFixture();
  if (!data.selected_analysis) throw new Error('Expected analysis');
  data.selected_analysis.resume_pending = true;
  server.use(http.get('/api/tasks/:id/overview', () => HttpResponse.json(data)));
  show();
  expect(await screen.findByRole('link', { name: 'Ответить на вопрос' })).toBeVisible();
  expect(screen.getByText(/Ожидает решения/)).toBeVisible();
});

it('links an open risk to its basis even with no open questions', async () => {
  const data = overviewFixture();
  const risk = fixtureId('open-risk');
  if (!data.selected_analysis) throw new Error('Missing analysis');
  data.selected_analysis.open_risks_count = 1;
  data.selected_analysis.open_questions_count = 0;
  data.questions = [];
  data.next_action = {
    kind: 'view_analysis',
    href: data.selected_analysis.href,
    question_id: null,
    question: null,
  };
  server.use(
    http.get('/api/tasks/:task/overview', () => HttpResponse.json(data)),
    http.get('/api/extractions/' + runId + '/clarifications', () =>
      HttpResponse.json({
        run_id: runId,
        history_id: taskId,
        metadata: null,
        questions: [],
        decisions: [],
        requirements: [],
        completed_cycles: [],
        conflict_assessments: [],
        risks: [
          {
            id: risk,
            decision_id: fixtureId('decision'),
            consequences: 'Переполнение',
            mitigation: 'Квоты',
            status: 'open',
            resolution_reason: null,
          },
        ],
      }),
    ),
  );
  show();
  const link = await screen.findByRole('link', { name: /Переполнение/ });
  expect(within(link).getByText('Квоты')).toBeVisible();
  expect(link).toHaveAttribute('href', '/questions?run=' + runId + '&tab=risks&risk=' + risk);
});
it('opens the matching first design before acceptance and offers a switch from an older draft', async () => {
  const data = overviewFixture();
  data.architecture = {
    draft_version: 3,
    last_valid_version: 3,
    valid: true,
    analysis_id: runId,
    cycle: 0,
    selected_analysis_matches: true,
    views_count: 0,
    has_more_views: false,
    ready_artifacts_count: 0,
    expected_artifacts_count: 7,
    views: [],
    available_artifacts: [],
  };
  const current = { kind: 'draft', version: 3, digest: 'a'.repeat(64) };
  const previous = { kind: 'draft', version: 2, digest: 'b'.repeat(64) };
  const id = fixtureId('matching-proposal');
  const ready = {
    base_version: 3,
    base_digest: current.digest,
    chat_id: fixtureId('chat'),
    created_at: '2026-01-01T12:00:00Z',
    parent_proposal_id: null,
    proposal_id: id,
    request_text: 'Создать проект',
    requirement: {
      cycle: 0,
      digest: 'c'.repeat(64),
      namespace: fixtureId('namespace'),
      resume_version: 0,
      run_id: runId,
      title: 'Проект',
    },
    status: 'ready',
    task_id: taskId,
  };
  server.use(
    http.get('/api/tasks/:id/overview', () => HttpResponse.json(data)),
    http.get('/api/tasks/:id/diagram-sources', () =>
      HttpResponse.json(
        [current, previous].map((source) => ({
          source,
          created_at: null,
          label: 'Снимок ' + source.version,
        })),
      ),
    ),
    http.get('/api/tasks/:id/proposals', () =>
      HttpResponse.json([
        { ...ready, base_digest: previous.digest, proposal_id: fixtureId('stale') },
        ready,
      ]),
    ),
    http.post('/api/tasks/:id/draft-export/A-04.html', () =>
      HttpResponse.html(
        '<main><h1>A-04</h1><section class="empty-catalog"><h2>Здесь пока нет систем</h2></section></main>',
      ),
    ),
    http.post('/api/tasks/:id/draft-export/preview', async ({ request }) =>
      HttpResponse.json({
        pin: {
          task_id: taskId,
          draft: (await request.text()).includes(previous.digest) ? previous : current,
          journal_digest: 'c'.repeat(64),
        },
        available: ['A-01.html', 'A-02.html', 'A-04.html', 'A-06.json', 'A-07.html'],
        questions: [],
        risks: [],
      }),
    ),
  );
  show('/artifacts', createTaskScope(taskId));
  expect(await screen.findByRole('link', { name: 'Проверить предложение' })).toHaveAttribute(
    'href',
    '/tasks/' + taskId + '/proposals/' + id,
  );
  expect(screen.queryByText('A-04')).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: /Открыть .*Каталог систем/ }));
  const preview = within(
    await screen.findByRole('dialog', {
      name: 'Каталог систем и матрица интеграций · Черновик №3',
    }),
  );
  expect(await preview.findByText('Здесь пока нет систем')).toBeVisible();
  expect(preview.getByRole('link', { name: 'Проверить предложение' })).toHaveAttribute(
    'href',
    '/tasks/' + taskId + '/proposals/' + id,
  );
  await userEvent.click(preview.getByRole('button', { name: 'Закрыть просмотр' }));
  await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Редакция комплекта' }), '2');
  await userEvent.click(await screen.findByRole('button', { name: 'Перейти к редакции №3' }));
  expect(await screen.findByRole('link', { name: 'Проверить предложение' })).toBeVisible();
});
