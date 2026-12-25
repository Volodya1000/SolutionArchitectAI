import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { proposalFixture } from '../../../shared/api/resources/proposal-test-fixtures';
import { fixtureId } from '../../../shared/api/resources/test-network-fixtures';
import { DecisionSummary } from './dialogue-summary';

function row(path: string, author?: string) {
  const provenance = author
    ? { kind: 'manual', author }
    : { kind: 'ai', author: 'ArchitectureDesignAgent' };
  return { path, before: null, after: JSON.stringify({ provenance }) };
}
const a = fixtureId('Anna');
const b = fixtureId('Boris');
const manual = row('relationships/flow', a);
const ai = row('decisions/change');
it.each([
  { name: 'AI', diff: [ai], request: 'Анна', label: 'Предложение ИИ' },
  { name: 'manual', diff: [manual], request: 'Анна', label: 'Уточнил вручную · ' + a },
  { name: 'inherited', diff: [manual], request: 'Борис', label: 'Уточнил вручную · ' + a },
  {
    name: 'mixed',
    diff: [manual, row('relationships/call', b), ai],
    request: 'Борис',
    label: 'Содержит ручные уточнения',
  },
  { name: 'accepted', diff: [manual], request: 'Борис', label: 'Уточнил вручную · ' + a },
  {
    name: 'incomplete manual decision',
    diff: [
      {
        path: 'decisions/change',
        before: null,
        after: JSON.stringify({ provenance: { kind: 'manual' } }),
      },
    ],
    request: 'Борис',
    label: 'Содержит ручные уточнения',
  },
  {
    name: 'two manual authors',
    diff: [manual, row('decisions/change', b)],
    request: 'Борис',
    label: 'Содержит ручные уточнения',
  },
  { name: 'legacy', diff: proposalFixture.diff, request: 'Борис', label: 'Запрос · Борис' },
])('shows confirmed authorship for $name', ({ name, diff, request, label }) => {
  const accepted = name === 'accepted';
  const proposal = {
    ...proposalFixture,
    diff,
    author_name: request,
    parent_proposal_id: request === 'Борис' ? fixtureId('parent') : null,
    ...(accepted ? { status: 'accepted' as const, decision_actor_name: 'Вера' } : {}),
  };
  render(<DecisionSummary proposal={proposal}>{null}</DecisionSummary>);
  const summary = screen.getByRole('region', { name: 'Предмет и решение' });
  expect(summary).toHaveTextContent(label);
  expect(summary).toHaveTextContent('Запрос · ' + request);
  expect(summary).not.toHaveTextContent('Уточнил вручную · Борис');
  if (label.includes(a)) {
    expect(screen.getByText(label)).not.toBeVisible();
    expect(screen.getByText('Идентификатор автора правки')).toBeVisible();
  }
  if (accepted) expect(summary).toHaveTextContent('Решение · Вера');
});
