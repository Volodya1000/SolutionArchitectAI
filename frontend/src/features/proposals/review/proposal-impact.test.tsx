import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { proposalFixture } from '../../../shared/api/resources/proposal-test-fixtures';
import type { ProposalView } from '../../../shared/api/resources/proposals';
import { fixtureId } from '../../../shared/api/resources/test-network-fixtures';
import { ProposalImpact } from './proposal-impact';
import { ProposalDiff } from './proposal-diff';

const requirement = proposalFixture.requirement;
const subject = { id: fixtureId('loader'), kind: 'object', revision: 2 };
const assignment = `Component [${subject.id}] is responsible for requirement [${requirement.id}] revision ${requirement.revision}: ${requirement.text}\n${proposalFixture.rationale}`;
const decision = {
  id: fixtureId('assignment'),
  proposal: assignment,
  alternative: 'Выделить отдельный обработчик.',
  approval: {},
  provenance: { author: 'architecture-design', kind: 'proposal' },
  migration_note: null,
  requirement_refs: [{ id: requirement.id, revision: requirement.revision }],
  subject_refs: [subject],
};

function component(name: string): ProposalView['evidence'][number] {
  return {
    claim: 'Назначен исполнитель.',
    ref: 'C2',
    kind: 'object',
    entity_id: subject.id,
    revision: subject.revision,
    quote: 'Дневная загрузка продаж.',
    context_text: `name: ${name}\nkind: component\ndeployment: Отдельное\nresponsibility: Дневная загрузка продаж.\nrole: sales`,
    sources: [],
    analysis_ref: null,
  };
}

const loader = component('Загрузчик продаж');

function preview(evidence: ProposalView['evidence'], candidate = decision): ProposalView {
  return {
    ...proposalFixture,
    evidence,
    diff: [
      {
        path: `decisions/${candidate.id}.json`,
        before: null,
        after: JSON.stringify(candidate),
      },
    ],
  };
}

it('показывает исполнителя и редакцию требования, сохраняя исходные данные решения', () => {
  const proposal = preview([
    loader,
    loader,
    { ...component('Другой'), entity_id: fixtureId('other') },
  ]);
  render(
    <>
      <ProposalImpact proposal={proposal} />
      <ProposalDiff proposal={proposal} />
    </>,
  );
  const impact = screen.getByRole('region', { name: 'Последствия изменения' });
  expect(impact).toHaveTextContent('исполнителя для R-01 (редакция №3) — «Загрузчик продаж»');
  expect(impact).not.toHaveTextContent(subject.id);
  expect(screen.getByText(JSON.stringify(decision))).toBeInTheDocument();
});

it.each([
  ['двух названиях', preview([loader, component('Другой')])],
  ['другой редакции объекта', preview([{ ...loader, revision: 1 }])],
  [
    'другой редакции требования',
    preview([loader], { ...decision, requirement_refs: [{ id: requirement.id, revision: 2 }] }),
  ],
  ['чужой цитате', preview([{ ...loader, quote: 'Другая обязанность' }])],
  [
    'дополнительном условии',
    preview([loader], { ...decision, proposal: assignment + ' Только до 06:15.' }),
  ],
] as const)('сохраняет полный текст при %s', (_, proposal) => {
  render(<ProposalImpact proposal={proposal} />);
  const impact = screen.getByRole('region', { name: 'Последствия изменения' });
  expect(impact).toHaveTextContent(assignment.replaceAll('\n', ' '));
  if (proposal.diff[0]?.after?.includes('06:15'))
    expect(impact).toHaveTextContent('Только до 06:15.');
});
