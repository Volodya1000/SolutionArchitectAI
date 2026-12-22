import { defaultTaskId } from '../../../shared/api/scope/task-address';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import {
  proposalFixture,
  proposalProgressFixture,
} from '../../../shared/api/resources/proposal-test-fixtures';
import { fixtureHash, fixtureId } from '../../../shared/api/resources/test-network-fixtures';
import { sessionStore } from '../../../shared/storage/session-storage';
import { ProposalCard } from './proposal-card';

const server = setupServer(
  http.get('/api/tasks/:task/proposals/:proposal/status', () =>
    HttpResponse.json(proposalProgressFixture()),
  ),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterEach(() => {
  server.resetHandlers();
  sessionStore.clear();
});
afterAll(() => server.close());
function show() {
  return render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
        })
      }
    >
      <ProposalCard taskId={fixtureId('task')} messageId={proposalFixture.proposal_id} />
    </QueryClientProvider>,
  );
}

it('preserves unknown conditions as visible conditions of the proposed choice', async () => {
  server.use(
    http.get('/api/tasks/:task/proposals/:proposal', () =>
      HttpResponse.json({
        ...proposalFixture,
        unknown_conditions: [
          'Неизвестен допустимый размер дневной загрузки.',
          'Нужна оценка стоимости отдельного обработчика.',
        ],
        gap: null,
        dependent_decision: null,
      }),
    ),
  );
  show();
  const conditions = await screen.findByRole('region', { name: 'Неизвестные условия' });
  expect(
    within(conditions).getByText('Неизвестен допустимый размер дневной загрузки.'),
  ).toBeVisible();
  expect(
    within(conditions).getByText('Нужна оценка стоимости отдельного обработчика.'),
  ).toBeVisible();
  expect(screen.getByText(proposalFixture.alternative!)).not.toBeVisible();
  await userEvent.click(screen.getByText('Аргументы и альтернатива'));
  expect(screen.getByText(proposalFixture.alternative!)).toBeVisible();
});

it('shows the missing fact and dependent decision alongside a needs-input question', async () => {
  server.use(
    http.get('/api/tasks/:task/proposals/:proposal/status', () =>
      HttpResponse.json(proposalProgressFixture('needs_input')),
    ),
    http.get('/api/tasks/:task/proposals/:proposal', () =>
      HttpResponse.json({
        ...proposalFixture,
        status: 'needs_input',
        diff: [],
        actions: ['revise'],
        question: 'Кто сопровождает загрузчик?',
        gap: 'В каталоге не указан владелец сопровождения.',
        dependent_decision: 'Назначение ответственности за дневную загрузку.',
        unknown_conditions: [],
      }),
    ),
  );
  show();
  expect(await screen.findByText('Кто сопровождает загрузчик?')).toBeVisible();
  const missing = screen.getByRole('region', { name: 'Недостающие сведения' });
  expect(within(missing).getByText('В каталоге не указан владелец сопровождения.')).toBeVisible();
  const dependency = screen.getByRole('region', { name: 'Зависимое решение' });
  expect(
    within(dependency).getByText('Назначение ответственности за дневную загрузку.'),
  ).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Принять в черновик' })).not.toBeInTheDocument();
});

it('distinguishes an analysis question, a saved answer and a risk using their own pinned identities', async () => {
  const runId = fixtureId('analysis-run');
  const questionId = fixtureId('analysis-question');
  const answerId = fixtureId('analysis-answer');
  const riskId = fixtureId('analysis-risk');
  const versionId = fixtureId('evidence-version');
  const shared = {
    run_id: runId,
    cycle: 1,
    question_id: questionId,
    question_revision: 2,
    source_versions: [{ version_id: versionId, sha256: fixtureHash('evidence-bytes') }],
    answer_kind: null,
    status: null,
    author: null,
    created_at: null,
    unverified_assumption: false,
  };
  server.use(
    http.get('/api/tasks/:task/proposals/:proposal', () =>
      HttpResponse.json({
        ...proposalFixture,
        unknown_conditions: [],
        gap: null,
        dependent_decision: null,
        evidence: [
          {
            claim: 'Уточнение режима загрузки.',
            ref: 'Q1',
            kind: 'question',
            entity_id: questionId,
            revision: 2,
            quote: 'Нужно ли обслуживать запросы во время загрузки?',
            sources: [],
            analysis_ref: {
              ...shared,
              kind: 'question',
              id: questionId,
              revision: 2,
              decision_id: null,
            },
          },
          {
            claim: 'Пользовательские запросы остаются доступными.',
            ref: 'A1',
            kind: 'answer',
            entity_id: answerId,
            revision: 4,
            quote: 'Да, обслуживание запросов должно продолжаться.',
            sources: [],
            analysis_ref: {
              ...shared,
              kind: 'answer',
              id: answerId,
              revision: 4,
              decision_id: answerId,
            },
          },
          {
            claim: 'Оценка риска загрузки.',
            ref: 'RK1',
            kind: 'risk',
            entity_id: riskId,
            revision: 3,
            quote: 'Объём загрузки пока не проверен.',
            sources: [],
            analysis_ref: { ...shared, kind: 'risk', id: riskId, revision: 3, decision_id: null },
          },
        ],
      }),
    ),
  );
  show();
  await userEvent.click(await screen.findByText('Основания утверждений (3)'));
  const answer = await screen.findByRole('region', {
    name: 'Пользовательские запросы остаются доступными.',
  });
  expect(within(answer).getByText('Сохранённый ответ архитектора')).toBeVisible();
  expect(within(answer).getByText('Да, обслуживание запросов должно продолжаться.')).toBeVisible();
  const question = screen.getByRole('region', { name: 'Уточнение режима загрузки.' });
  expect(within(question).getByText('Вопрос анализа')).toBeVisible();
  expect(within(question).queryByText('Сохранённый ответ архитектора')).not.toBeInTheDocument();
  const risk = screen.getByRole('region', { name: 'Оценка риска загрузки.' });
  expect(within(risk).getByText('Риск анализа')).toBeVisible();
  await userEvent.click(within(answer).getByText('Сведения об основании анализа'));
  expect(within(answer).getByText(`Анализ: ${runId}`)).toBeVisible();
  expect(within(answer).getByText('Цикл анализа: 2')).toBeVisible();
  expect(within(answer).getByText(`Ответ: ${answerId} · редакция №4`)).toBeVisible();
  expect(within(answer).getByText(`Вопрос: ${questionId} · редакция №2`)).toBeVisible();
  expect(within(answer).getByText(`Решение: ${answerId}`)).toBeVisible();
  expect(within(answer).getByText(`SHA-256: ${fixtureHash('evidence-bytes')}`)).toBeVisible();
  expect(within(answer).getByRole('link', { name: 'Версия источника 1' })).toHaveAttribute(
    'href',
    `/documents?version=${versionId}&run=${runId}`,
  );
  expect(
    within(answer).queryByText(proposalFixture.requirement.id, { exact: false }),
  ).not.toBeInTheDocument();
});

it('marks an unverified assumption and preserves its full context, author, time and decision identity', async () => {
  const answerId = fixtureId('assumption');
  const questionId = fixtureId('assumption-question');
  const createdAt = '2026-11-30T11:12:13Z';
  server.use(
    http.get('/api/tasks/:task/proposals/:proposal', () =>
      HttpResponse.json({
        ...proposalFixture,
        unknown_conditions: [],
        gap: null,
        dependent_decision: null,
        evidence: [
          {
            claim: 'Предполагается малый объём загрузки.',
            ref: 'A2',
            kind: 'answer',
            entity_id: answerId,
            revision: 2,
            quote: 'Объём загрузки небольшой.',
            context_text: 'Объём загрузки небольшой — это допущение, оценка ещё не проверена.',
            sources: [],
            analysis_ref: {
              kind: 'answer',
              id: answerId,
              revision: 2,
              run_id: fixtureId('assumption-run'),
              cycle: 0,
              question_id: questionId,
              question_revision: 3,
              decision_id: answerId,
              source_versions: [],
              answer_kind: 'assumption',
              status: 'pending',
              author: 'Иван Архитектор',
              created_at: createdAt,
              unverified_assumption: true,
            },
          },
        ],
      }),
    ),
  );
  show();
  await userEvent.click(await screen.findByText('Основания утверждений (1)'));
  const claim = await screen.findByRole('region', { name: 'Предполагается малый объём загрузки.' });
  expect(within(claim).getByRole('alert')).toHaveTextContent('Допущение не подтверждено');
  expect(
    within(claim).getByText('Объём загрузки небольшой — это допущение, оценка ещё не проверена.'),
  ).toBeVisible();
  await userEvent.click(within(claim).getByText('Сведения об основании анализа'));
  expect(within(claim).getByText('Тип ответа: допущение')).toBeVisible();
  expect(within(claim).getByText('Статус: ожидает проверки')).toBeVisible();
  expect(within(claim).getByText('Автор: Иван Архитектор')).toBeVisible();
  expect(within(claim).getByLabelText('Время сохранённого ответа')).toHaveAttribute(
    'datetime',
    createdAt,
  );
  expect(within(claim).getByText(`Решение: ${answerId}`)).toBeVisible();
  expect(within(claim).getByText(`Вопрос: ${questionId} · редакция №3`)).toBeVisible();
});

it('opens server-provided immutable document and fragment URLs for requirement and claim sources', async () => {
  const documentUrl = `/documents?version=${fixtureId('parsed-version')}&fragment=${fixtureId('parsed-fragment')}`;
  server.use(
    http.get('/api/document-versions/:version', () => new HttpResponse(null, { status: 404 })),
  );
  const claimUrl = `/documents?version=${fixtureId('catalogue-version')}&fragment=${fixtureId('catalogue-fragment')}`;
  server.use(
    http.get('/api/tasks/:task/proposals/:proposal', () =>
      HttpResponse.json({
        ...proposalFixture,
        unknown_conditions: [],
        gap: null,
        dependent_decision: null,
        requirement: {
          ...proposalFixture.requirement,
          sources: [{ ...proposalFixture.requirement.sources[0]!, view_url: documentUrl }],
        },
        evidence: [
          {
            claim: 'Подтверждённая ответственность загрузчика.',
            ref: 'O1',
            kind: 'component',
            entity_id: fixtureId('loader'),
            revision: 1,
            quote: 'Загрузчик импортирует продажи.',
            context_text: 'Загрузчик импортирует продажи по расписанию.',
            analysis_ref: null,
            sources: [
              {
                id: fixtureId('catalogue-source'),
                quote: 'Импорт продаж.',
                locator: 'Каталог § 3',
                view_url: claimUrl,
              },
            ],
          },
        ],
      }),
    ),
  );
  show();
  expect(await screen.findByRole('link', { name: 'BRD § 2' })).toHaveAttribute('href', documentUrl);
  expect(screen.getByRole('link', { name: 'Каталог § 3' })).toHaveAttribute('href', claimUrl);
});

it('groups four fragments of one version and separates same-name documents and versions', async () => {
  const versions = ['one', 'two', 'other'].map((key, index) => ({
    task_id: defaultTaskId,
    file_id: fixtureId(index === 2 ? 'other-file' : 'file'),
    version_id: fixtureId(key),
    original_name: 'BRD.pdf',
    mime_type: 'application/pdf',
    size: 100,
    sha256: fixtureHash(key),
    storage_key: key,
    uploaded_at: '2026-12-10T12:00:00Z',
  }));
  const sources = [0, 0, 0, 0, 1, 2].map((v, index) => ({
    id: fixtureId('pin' + index),
    quote: 'Условие ' + index,
    locator: index === 0 ? 'Строки 5 · Каталог' : 'Страницы 1',
    view_url:
      '/documents?version=' +
      versions[v]!.version_id +
      '&fragment=' +
      fixtureId('fragment' + index),
  }));
  server.use(
    http.get('/api/document-versions/:version', ({ params }) =>
      HttpResponse.json(versions.find((v) => v.version_id === params.version)),
    ),
    http.get('/api/documents/:file/versions', ({ params }) =>
      HttpResponse.json(versions.filter((v) => v.file_id === params.file).reverse()),
    ),
    http.get('/api/tasks/:task/proposals/:proposal', () =>
      HttpResponse.json({
        ...proposalFixture,
        requirement: { ...proposalFixture.requirement, sources },
      }),
    ),
  );
  show();
  expect(await screen.findByText('Источники · №1 · BRD.pdf · v1')).toBeVisible();
  expect(await screen.findByText('Источники · №2 · BRD.pdf · v2')).toBeVisible();
  expect(await screen.findByText('Источники · №3 · BRD.pdf · v1')).toBeVisible();
  expect(screen.queryByText(/Строки 5/)).not.toBeInTheDocument();
  const links = screen.getAllByRole('link', { name: /Каталог|Страницы 1/ });
  expect(links.map((link) => link.getAttribute('href'))).toEqual(
    sources.map((source) => source.view_url),
  );
});
