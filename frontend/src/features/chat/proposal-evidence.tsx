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

const evidenceKinds: Readonly<Record<string, string>> = {
  requirement: 'Требование',
  rule: 'Правило',
  asset: 'Объект каталога',
  component: 'Компонент',
  decision: 'Решение',
  answer: 'Ответ архитектора',
};

export function ProposalClaims({ proposal, taskId }: { proposal: ProposalView; taskId: string }) {
  if (proposal.evidence.length === 0) return null;
  return (
    <section aria-label="Основания утверждений" className="proposal-claims">
      <h4>Основания утверждений</h4>
      {proposal.evidence.map((evidence, index) => (
        <section key={index} aria-label={evidence.claim} className="proposal-evidence">
          <h5>{evidence.claim}</h5>
          <p>
            {evidence.ref} · {evidenceKinds[evidence.kind] ?? evidence.kind} · редакция №
            {evidence.revision}
          </p>
          <blockquote>{evidence.quote}</blockquote>
          {evidence.sources.map((source, sourceIndex) => (
            <div key={sourceIndex}>
              <blockquote>{source.quote}</blockquote>
              <a
                href={proposalSource(taskId, proposal.base_version, source.id)}
                target="_blank"
                rel="noreferrer"
              >
                {source.locator}
              </a>
            </div>
          ))}
          <details>
            <summary>Предметная ссылка</summary>
            <p>{evidence.entity_id}</p>
          </details>
        </section>
      ))}
    </section>
  );
}
