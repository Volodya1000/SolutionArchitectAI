import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { expect, it } from 'vitest';
import { clarificationSchema } from '../../shared/api/clarifications';
import { fixtureId } from '../../shared/api/test-network-fixtures';
import { QuestionsPanel } from './questions-panel';

it('opens an answered question by its address under the open filter and preserves its outstanding risk', async () => {
  const questionId = fixtureId('answered-question');
  const view = clarificationSchema.parse({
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
  expect(screen.getByText('Принято допущение')).toBeVisible();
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
