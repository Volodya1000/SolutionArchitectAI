import { DiscussButton } from '../discussion/discuss-button';
import { MitigationEditor } from '../mitigation/mitigation-editor';
import { displayText } from '../../../shared/ui/content/display-text';
import { TaskLink as Link } from '../../../shared/ui/navigation/task-link';
import { type ClarificationView } from '../../../shared/api/resources/clarifications';

const statuses = { open: 'Открыт', closed: 'Закрыт', realized: 'Реализовался' } as const;

export function ClarificationRisks({
  view,
  tabbed = false,
}: {
  view: ClarificationView;
  tabbed?: boolean;
}) {
  if (view.risks.length === 0) return <p className="notice">Рисков допущений нет.</p>;
  return (
    <section className="clarifications" aria-label="Риски A-07">
      <h2>Риски A-07</h2>
      {view.risks.map((risk) => (
        <article
          className="surface-card clarification-card"
          key={risk.id}
          id={`risk-${risk.id}`}
          tabIndex={-1}
        >
          <h3>Риск допущения</h3>
          <dl className="metadata-grid">
            <dt>Последствия</dt>
            <dd>{displayText(risk.consequences)}</dd>
            <dt>Снижение</dt>
            <dd>{displayText(risk.mitigation)}</dd>
            <dt>Статус</dt>
            <dd>{statuses[risk.status]}</dd>
            {risk.resolution_reason && (
              <>
                <dt>Причина решения</dt>
                <dd>{displayText(risk.resolution_reason)}</dd>
              </>
            )}
          </dl>
          <Link
            className="text-link"
            to={`${tabbed ? `/questions?run=${encodeURIComponent(view.run_id)}&questions=all` : ''}#decision-${risk.decision_id}`}
          >
            Допущение A-01
          </Link>
          <RiskActions view={view} risk={risk} />
        </article>
      ))}
    </section>
  );
}

function RiskActions({
  view,
  risk,
}: {
  view: ClarificationView;
  risk: ClarificationView['risks'][number];
}) {
  const decision = view.decisions.find((item) => item.decision_id === risk.decision_id);
  if (!decision) return null;
  return (
    <>
      <p>
        Допущение · редакция {decision.revision} · {decision.text}
      </p>
      {risk.status === 'open' && decision.resolution === 'pending' && (
        <DiscussButton
          label="Обсудить меры"
          subject={{
            kind: 'assumption',
            run_id: view.run_id,
            decision_id: decision.decision_id,
            revision: decision.revision,
          }}
        />
      )}
      <MitigationEditor basis={{ risk, decision }} />
    </>
  );
}
