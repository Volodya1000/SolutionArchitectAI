import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { expect, it } from 'vitest';
import { clarificationSchema } from '../../shared/api/resources/clarifications';
import { fixtureId } from '../../shared/api/resources/test-network-fixtures';
import { QuestionsPanel } from './questions-panel';

it('opens an answered question by its address under the open filter and preserves its outstanding risk', async () => {
  const questionId = fixtureId('answered-question');
  const view = questionView();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter
        initialEntries={[`/questions?run=${view.run_id}&questions=open&question=${questionId}`]}
      >
        <QuestionsPanel view={view} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  expect(screen.getByRole('region', { name: 'Какой срок?' })).toHaveFocus();
  expect(screen.getByRole('heading', { name: 'Какой срок?', level: 2 })).toBeVisible();
  expect(screen.queryByRole('heading', { name: 'Какой срок?', level: 3 })).not.toBeInTheDocument();
  expect(screen.getByText('Допущение')).toBeVisible();
  expect(screen.getByRole('button', { name: 'Открытые 0' })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  expect(screen.getByRole('button', { name: 'Все вопросы 1' })).toBeVisible();
  expect(screen.queryByRole('textbox', { name: 'Ответ архитектора' })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Открытые риски 1' }));
  expect(screen.getByText('Срок может быть нарушен')).toBeVisible();
  expect(screen.getByRole('link', { name: 'Допущение A-01' })).toHaveAttribute(
    'href',
    `/questions?run=${view.run_id}&questions=all#decision-${fixtureId('decision')}`,
  );
});

function questionView() {
  const questionId = fixtureId('answered-question');
  return clarificationSchema.parse({
    run_id: fixtureId('selected-run'),
    history_id: fixtureId('history'),
    initialized: true,
    cycle: 3,
    completed_cycles: [],
    conflict_assessments: [],
    decisions: [],
    requirements: [],
    metadata: null,
    questions: [
      {
        id: questionId,
        gap_key: 'deadline',
        revision: 2,
        text: 'Какой срок?',
        basis: 'Срок не определён',
        dependent_decision: 'Расписание',
        blocking: true,
        requirement_ids: [fixtureId('requirement')],
        sources: [],
        status: 'assumed',
        previous_basis: null,
        previous_sources: [],
        mandatory_conflict: null,
        source_fingerprints: {},
        requirement_fingerprints: {},
        requirement_basis_fingerprints: {},
      },
    ],
    risks: [
      {
        id: fixtureId('risk'),
        decision_id: fixtureId('decision'),
        consequences: 'Срок может быть нарушен',
        mitigation: 'Проверить замером',
        status: 'open',
        resolution_reason: null,
      },
    ],
  });
}

it('distinguishes an empty blocker filter from an open nonblocking question', () => {
  const view = questionView();
  const question = view.questions[0];
  if (!question) throw new Error('Expected a question fixture');
  view.questions = [{ ...question, status: 'open', blocking: false }];
  view.risks = [];
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[`/questions?run=${view.run_id}&questions=blocking`]}>
        <QuestionsPanel view={view} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  expect(screen.getByRole('button', { name: 'Открытые 1' })).toBeVisible();
  expect(screen.getByRole('button', { name: 'Блокирующие 0' })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  expect(screen.getByText('Блокирующих вопросов нет.')).toBeVisible();
  expect(screen.queryByText('Открытых вопросов нет.')).not.toBeInTheDocument();
});
