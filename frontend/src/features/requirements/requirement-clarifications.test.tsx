import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { expect, it } from 'vitest';
import { questionSchema, type Decision } from '../../shared/api/resources/clarifications';
import { fixtureId } from '../../shared/api/resources/test-network-fixtures';
import { RequirementClarifications } from './requirement-clarifications';

it('shows only the current question revision as an active requirement condition', () => {
  const question = questionSchema.parse({
    id: fixtureId('question'),
    gap_key: 'retention',
    revision: 2,
    text: 'Срок хранения?',
    basis: 'Обязательное правило',
    dependent_decision: 'Хранилище',
    blocking: true,
    requirement_ids: [fixtureId('requirement')],
    sources: [],
    status: 'answered',
    previous_basis: null,
    previous_sources: [],
    mandatory_conflict: null,
    source_fingerprints: {},
    requirement_fingerprints: {},
    requirement_basis_fingerprints: {},
  });
  const previous: Decision = {
    operation_id: fixtureId('operation'),
    run_id: fixtureId('run'),
    question_id: question.id,
    question_revision: 1,
    decision_id: fixtureId('old-decision'),
    kind: 'assumption',
    text: 'Временно удалять через 7 дней',
    basis: 'Допущение',
    author_id: fixtureId('actor'),
    author: 'Архитектор',
    created_at: '2026-11-28T00:00:00Z',
    requirement_ids: question.requirement_ids,
    source_versions: [],
    assumption: null,
    risk_id: null,
    resolution: 'confirmed',
    resolution_reason: 'Проверено',
    revision: 1,
    resolved_by: null,
    previous_revisions: [],
    resolved_author: null,
    resolved_at: null,
  };
  const current: Decision = {
    ...previous,
    decision_id: fixtureId('current-decision'),
    question_revision: 2,
    kind: 'answer',
    text: 'Хранить минимум 30 дней',
    revision_author: 'Пересмотревший B',
    revision_author_id: fixtureId('revision-author'),
    revised_at: '2026-12-02T10:00:00Z',
    revision_reason: 'Уточнены условия',
  };
  render(
    <MemoryRouter>
      <RequirementClarifications
        runId={previous.run_id}
        requirementId={fixtureId('requirement')}
        questions={[question]}
        decisions={[previous, current]}
      />
    </MemoryRouter>,
  );
  expect(screen.getByText(current.text)).toBeVisible();
  expect(screen.getByText(/Первоначальный автор: Архитектор/)).toBeVisible();
  expect(screen.getByText(/Пересмотр: Пересмотревший B/)).toBeVisible();
  expect(screen.getByText(/Уточнены условия/)).toBeVisible();
  expect(screen.queryByText(previous.text)).not.toBeInTheDocument();
  expect(screen.getAllByText('Добавленное условие архитектора')).toHaveLength(1);
});
