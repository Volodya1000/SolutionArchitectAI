import type { ClarificationView } from '../../shared/api/resources/clarifications';
import { PinnedSource } from './discussion/discussion-subject';

const statuses = {
  candidate: 'Недостаточно оснований',
  confirmed: 'Обязательное противоречие подтверждено',
  refuted: 'Противоречие опровергнуто источником',
};

export function ConflictDiagnostics({
  view,
  headingLevel = 3,
}: {
  view: ClarificationView;
  headingLevel?: 2 | 3;
}) {
  const Heading = headingLevel === 2 ? 'h2' : 'h3';
  if (view.conflict_assessments.length === 0) return null;
  return (
    <details>
      <summary>Перепроверка противоречий: {view.conflict_assessments.length}</summary>
      {view.conflict_assessments.map((assessment) => (
        <section className="surface-card" key={assessment.requirement_id}>
          <Heading>{statuses[assessment.status]}</Heading>
          <p>{assessment.reason}</p>
          {assessment.sources.map((source, index) => (
            <PinnedSource
              key={`${source.fragment_id}:${index}`}
              source={source}
              runId={view.run_id}
              index={index}
              count={assessment.sources.length}
            />
          ))}
        </section>
      ))}
    </details>
  );
}
