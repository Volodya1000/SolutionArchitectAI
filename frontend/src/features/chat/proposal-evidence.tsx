import { proposalSource, type ProposalView } from '../../shared/api/proposals';

export function ProposalEvidence({
  requirement,
  taskId,
  version,
}: {
  requirement: ProposalView['requirement'];
  taskId: string;
  version: number;
}) {
  return (
    <section className="proposal-evidence" aria-label="Основание предложения">
      <h4>
        {requirement.code ? `${requirement.code} · ` : ''}
        {requirement.title}
      </h4>
      <p>Редакция требования №{requirement.revision}</p>
      <p>{requirement.text}</p>
      {requirement.sources.map((source) => (
        <div key={source.id}>
          <blockquote>{source.quote}</blockquote>
          <a href={proposalSource(taskId, version, source.id)} target="_blank" rel="noreferrer">
            {source.locator}
          </a>
        </div>
      ))}
      {requirement.sources.length === 0 && <p>У требования нет доступных цитат.</p>}
    </section>
  );
}
