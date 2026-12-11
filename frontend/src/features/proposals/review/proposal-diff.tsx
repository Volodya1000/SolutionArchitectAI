import { type ProposalView } from '../../../shared/api/resources/proposals';
export function ProposalDiff({ proposal }: { proposal: ProposalView }) {
  if (proposal.diff.length === 0) return null;
  return (
    <section aria-label="Предложенные изменения">
      <h4>Предложенные изменения</h4>
      <details className="proposal-diff">
        <summary>Изменения модели ({proposal.diff.length})</summary>
        <ProposalChanges changes={proposal.diff} />
      </details>
    </section>
  );
}

function ProposalChanges({ changes }: { changes: ProposalView['diff'] }) {
  return (
    <>
      {changes.map((change, index) => (
        <section key={index} aria-label={change.path}>
          <h4>{change.path}</h4>
          <div className="proposal-diff-columns">
            <div>
              <h5>До</h5>
              <pre>{change.before ?? 'Отсутствует'}</pre>
            </div>
            <div>
              <h5>После</h5>
              <pre>{change.after ?? 'Отсутствует'}</pre>
            </div>
          </div>
        </section>
      ))}
    </>
  );
}

const comparisonDiagnostics: Readonly<Record<string, string>> = {
  proposal_comparison_source_unavailable:
    'Источник текущей базы недоступен или не прошёл проверку. Сравнение недоступно.',
  proposal_comparison_unavailable: 'Текущая база не прошла проверку. Сравнение недоступно.',
  draft_version_conflict:
    'Черновик изменился после подготовки предложения. Требуется повторное рассмотрение.',
  git_head_conflict: 'Git HEAD изменился после подготовки предложения. Требуется проверка базы.',
};

export function ProposalStaleComparison({ proposal }: { proposal: ProposalView }) {
  const comparison = proposal.stale_base;
  if (!comparison) return null;
  return (
    <section aria-label="Что изменилось с момента предложения">
      <h4>Что изменилось с момента предложения</h4>
      <p>Текущая база: черновик №{comparison.version}</p>
      {comparison.diagnostic && (
        <p role="alert" className="notice">
          {comparisonDiagnostics[comparison.diagnostic] ??
            'Сравнение с текущей базой недоступно. Требуется проверка основания.'}
        </p>
      )}
      <StaleChanges comparison={comparison} />
      <details className="proposal-technical">
        <summary>Технические сведения текущей базы</summary>
        <p>Digest текущей базы: {comparison.digest}</p>
        <p>Текущий Git HEAD: {comparison.observed_head ?? 'недоступен'}</p>
      </details>
    </section>
  );
}

function StaleChanges({ comparison }: { comparison: NonNullable<ProposalView['stale_base']> }) {
  if (comparison.diff.length > 0)
    return (
      <details className="proposal-diff">
        <summary>Изменения базы ({comparison.diff.length})</summary>
        <ProposalChanges changes={comparison.diff} />
      </details>
    );
  return comparison.diagnostic ? null : <p>Содержимое модели не изменилось.</p>;
}
