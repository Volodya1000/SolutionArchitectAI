import { mockEmptyRefinements } from '../../shared/api/resources/refinement-test-fixtures';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupCheckedServer } from '../../shared/api/transport/http-test-fixtures';
import { MemoryRouter } from 'react-router';
import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { clarificationSchema } from '../../shared/api/resources/clarifications';
import { extractionSchema } from '../../shared/api/resources/extractions';
import { mockExtractions } from '../../shared/api/resources/extraction-test-fixtures';
import {
  fixtureId,
  storedModelProfileFixture,
} from '../../shared/api/resources/test-network-fixtures';
import { RunResult } from './run-result';
import { Requirements } from './requirements';

const requirementId = fixtureId('requirement');
const questionId = fixtureId('linked-question');
const riskId = fixtureId('risk');
const run = extractionSchema.parse({
  pipeline_versions: null,
  current_pipeline_versions: null,
  id: fixtureId('linked-run'),
  status: 'waiting_input',
  progress: { completed_parts: 1, total_parts: 1 },
  error_code: null,
  created_at: '2026-11-27T00:00:00Z',
  model: 'fake',
  model_profile: storedModelProfileFixture,
  contract_version: 'requirements-1',
  prompt_version: 'extract-3',
  version_ids: [],
  coverage: { warnings: [], complete: true, total_fragments: 1, processed_fragments: 1 },
  requirements: [
    {
      id: requirementId,
      category: 'functional',
      original_text: 'Хранить отчёты',
      normalized_text: 'Хранить отчёты',
      sources: [],
      status: 'needs_review',
    },
  ],
});
const question = {
  id: questionId,
  gap_key: 'retention',
  revision: 1,
  text: 'Каков срок хранения?',
  basis: 'Срок отсутствует',
  dependent_decision: 'Выбор хранилища',
  blocking: true,
  requirement_ids: [requirementId],
  sources: [],
  status: 'open',
  previous_basis: null,
  previous_sources: [],
  mandatory_conflict: null,
  source_fingerprints: {},
  requirement_fingerprints: {},
  requirement_basis_fingerprints: {},
};
const view = clarificationSchema.parse({
  run_id: run.id,
  history_id: fixtureId('history'),
  initialized: true,
  cycle: 0,
  resume_pending: false,
  questions: [{ ...question, id: fixtureId('first-question'), text: 'Каков объём?' }, question],
  decisions: [],
  risks: [
    {
      id: riskId,
      decision_id: fixtureId('decision'),
      consequences: 'Переполнение',
      mitigation: 'Квоты',
      status: 'open',
      resolution_reason: null,
    },
  ],
  requirements: run.requirements,
  completed_cycles: [],
  conflict_assessments: [],
  metadata: null,
});
const server = setupCheckedServer(
  mockEmptyRefinements(),
  http.get(`/api/extractions/${run.id}/clarifications`, () => HttpResponse.json(view)),
);
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }));
afterAll(() => server.close());
afterEach(() => server.resetHandlers());

function show(parameters: string, content = <RunResult run={run} />) {
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter initialEntries={[`/requirements?run=${run.id}${parameters}`]}>
        {content}
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

it.each([
  `&question=${questionId}`,
  `&question=${questionId}&requirement=${requirementId}`,
  `&tab=clarifications&question=${questionId}&requirement=${requirementId}#question-${questionId}`,
  `#question-${questionId}`,
])('opens the linked question and its answer form (%s)', async (parameters) => {
  show(parameters);
  const card = await screen.findByRole('region', { name: question.text });
  expect(screen.getByRole('tab', { name: 'Уточнения 2' })).toHaveAttribute('aria-selected', 'true');
  expect(within(card).getByRole('textbox', { name: 'Ответ архитектора' })).toBeVisible();
  await waitFor(() => expect(card).toHaveFocus());
});

it('explains a missing linked question and can return to all questions', async () => {
  show(`&question=${fixtureId('missing-question')}`);
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Вопрос не найден в выбранном анализе.',
  );
  await userEvent.click(screen.getByRole('button', { name: 'Показать все вопросы' }));
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('link', { name: /Каков срок хранения/ }));
  expect(screen.getByRole('region', { name: question.text })).toBeVisible();
});

it('keeps the linked question visible after it is answered in a blocker-only view', async () => {
  server.use(
    http.get(`/api/extractions/${run.id}/clarifications`, () =>
      HttpResponse.json({
        ...view,
        questions: [{ ...view.questions[1]!, status: 'answered' }, view.questions[0]!],
      }),
    ),
  );
  show(`&question=${questionId}&questions=blocking`);
  const card = await screen.findByRole('region', { name: question.text });
  expect(card).toHaveFocus();
  expect(
    within(card).queryByRole('textbox', { name: 'Ответ архитектора' }),
  ).not.toBeInTheDocument();
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
});

it.each([
  { filter: 'open', expected: ['Открытый блокирующий', 'Открытый необязательный'] },
  { filter: 'blocking', expected: ['Открытый блокирующий', 'Неурегулированное допущение'] },
])(
  'shows exactly the questions matching the $filter counter link',
  async ({ filter, expected }) => {
    server.use(
      http.get(`/api/extractions/${run.id}/clarifications`, () =>
        HttpResponse.json({
          ...view,
          questions: [
            { ...question, id: fixtureId('open-blocking'), text: 'Открытый блокирующий' },
            {
              ...question,
              id: fixtureId('open-optional'),
              text: 'Открытый необязательный',
              blocking: false,
            },
            {
              ...question,
              id: fixtureId('assumed-conflict'),
              text: 'Неурегулированное допущение',
              status: 'assumed',
              mandatory_conflict: 'Нарушено обязательное правило',
            },
            { ...question, id: fixtureId('answered'), text: 'Закрытый', status: 'answered' },
          ],
        }),
      ),
    );
    show(`&tab=clarifications&questions=${filter}`);
    const list = await screen.findByRole('region', { name: 'Уточнения требований' });
    const index = within(list).getByRole('navigation', { name: 'Список вопросов' });
    expect(within(index).getAllByRole('link')).toHaveLength(expected.length);
    for (const text of expected) {
      await userEvent.click(within(index).getByText(text));
      expect(within(list).getAllByRole('region')).toHaveLength(1);
      expect(within(list).getByRole('region', { name: text })).toBeVisible();
    }
  },
);

it.each([`&risk=${riskId}`, `#risk-${riskId}`, `&tab=risks#risk-${riskId}`])(
  'opens a risk link in the risks tab (%s)',
  async (parameters) => {
    show(parameters);
    expect(await screen.findByText('Переполнение')).toBeVisible();
    expect(screen.getByRole('tab', { name: 'Риски 1' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('article')).toHaveFocus();
  },
);

it('keeps direct requirement links focused and allows switching from the linked question', async () => {
  show(`&question=${questionId}&requirement=${requirementId}`);
  await screen.findByRole('region', { name: question.text });
  await userEvent.click(screen.getByRole('tab', { name: 'Требования 1' }));
  const row = screen.getByRole('row', { name: /Хранить отчёты/ });
  expect(row).toHaveFocus();
  expect(screen.getByRole('tab', { name: 'Требования 1' })).toHaveAttribute(
    'aria-selected',
    'true',
  );
});

it('returns to the overview for the same linked analysis even when another analysis is newer', async () => {
  server.use(...mockExtractions([{ ...run, id: fixtureId('newest-run') }, run]));
  show('', <Requirements />);
  expect(await screen.findByRole('table', { name: 'Кандидаты требований' })).toBeVisible();
  expect(screen.getByRole('combobox', { name: 'История извлечений' })).toHaveValue(run.id);
  expect(screen.getByRole('link', { name: 'Вернуться к обзору проектирования' })).toHaveAttribute(
    'href',
    `/?run=${run.id}`,
  );
});

it.each([
  { processed: 189, extra: [], blocking: false, ready: true },
  { processed: 188, extra: [], blocking: false, ready: false },
  { processed: 189, extra: ['pdf_pages_without_text:2'], blocking: false, ready: false },
  { processed: 189, extra: [], blocking: true, ready: false },
])(
  'checks the PDF cycle before linking to design ($processed, $extra, blocker $blocking)',
  async ({ processed, extra, blocking, ready }) => {
    const completed = {
      ...run,
      status: 'completed',
      coverage: {
        complete: false,
        total_fragments: 189,
        processed_fragments: processed,
        warnings: ['pdf_layout_and_tables_require_manual_review', ...extra],
      },
    };
    server.use(
      http.get(`/api/extractions/${run.id}/clarifications`, () =>
        HttpResponse.json({
          ...view,
          questions: blocking ? [question] : [],
          completed_cycles: [
            {
              cycle: 0,
              completed_at: run.created_at,
              requirements: run.requirements,
              decision_ids: [],
            },
          ],
        }),
      ),
      ...mockExtractions([completed]),
    );
    show('', <Requirements />);
    expect(await screen.findByRole('tab', { name: 'Риски 1' })).toBeVisible();
    expect(screen.getByText(/PDF: порядок текста и таблицы/)).toBeVisible();
    const link = screen.queryByRole('link', { name: 'Перейти к проектированию' });
    if (ready) {
      expect(screen.queryByText('Анализ завершён')).not.toBeInTheDocument();
      expect(link).toBeVisible();
      expect(link).toHaveAttribute('href', `/proposals?run=${run.id}&cycle=0&resume=0`);
    } else {
      expect(link).not.toBeInTheDocument();
    }
  },
);
