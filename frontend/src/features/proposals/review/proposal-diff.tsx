import { discussionDiagnostics } from '../../../shared/api/resources/proposals';
import { changeOrigin } from './proposal-authorship';
import { type ProposalView } from '../../../shared/api/resources/proposals';
export function ProposalDiff({ proposal, compact }: { proposal: ProposalView; compact?: boolean }) {
  if (proposal.diff.length === 0) return null;
  return (
    <section aria-label="Предложенные изменения">
      <h4>Предложенные изменения</h4>
      {(proposal.discussion || proposal.diff.some((change) => change.subject)) &&
        (compact ? (
          <details>
            <summary>Сравнить по схемам</summary>
            <SubjectDiff changes={proposal.diff} />
          </details>
        ) : (
          <SubjectDiff changes={proposal.diff} />
        ))}
      <details className="proposal-diff" open={Boolean(proposal.discussion)}>
        <summary>Изменения модели ({proposal.diff.length})</summary>
        <ProposalChanges changes={proposal.diff} />
      </details>
    </section>
  );
}

function ProposalChanges({
  changes,
  current,
}: {
  changes: ProposalView['diff'];
  current?: number;
}) {
  return (
    <>
      {changes.map((change, index) => (
        <section key={index} aria-label={change.path}>
          <h4>{change.path}</h4>
          <div className="proposal-diff-columns">
            <div>
              <h5>− Было</h5>
              <pre>{change.before ?? 'Отсутствует в базовой редакции'}</pre>
            </div>
            <div>
              <h5>{current === undefined ? '+ Предлагается' : 'Текущая база №' + current}</h5>
              <ChangeAuthor origin={changeOrigin(change.after)} />
              <pre>{change.after ?? 'Удалено из модели'}</pre>
            </div>
          </div>
        </section>
      ))}
    </>
  );
}

const comparisonDiagnostics: Readonly<Record<string, string>> = {
  ...discussionDiagnostics,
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
        <ProposalChanges changes={comparison.diff} current={comparison.version} />
      </details>
    );
  return comparison.diagnostic ? null : <p>Содержимое модели не изменилось.</p>;
}

export function SubjectDiff({ changes }: { changes: ProposalView['diff'] }) {
  const subjects = changes.flatMap((d) =>
    d.subject ? [{ ...d.subject, origin: changeOrigin(d.after) }] : [],
  );
  return (
    <div className="subject-diff">
      {(['data', 'interactions', 'both'] as const).map((kind) => {
        const rows = subjects.filter((s) => s.projection === kind);
        if (kind === 'both' && !rows.length) return null;
        return (
          <section key={kind}>
            <h5>
              {
                {
                  data: 'Данные и потоки · A-02/A-03',
                  interactions: 'Системы и вызовы · A-04/A-05',
                  both: 'Общие объекты',
                }[kind]
              }
            </h5>
            {!rows.length && <p>Прямых изменений нет.</p>}
            {rows.map(({ before, after, origin }, index) => (
              <div key={index} className="subject-pair">
                <div>
                  <strong>− Было</strong>
                  <p>{before ?? 'Отсутствует в базовой редакции'}</p>
                </div>
                <div>
                  <strong>+ Предлагается</strong>
                  <ChangeAuthor origin={origin} />
                  <p>{after}</p>
                </div>
              </div>
            ))}
          </section>
        );
      })}
    </div>
  );
}

function ChangeAuthor({ origin }: { origin: ReturnType<typeof changeOrigin> }) {
  if (origin === 'manual') return <small> · Уточнено вручную</small>;
  if (origin === 'ai') return <small> · Предложено ИИ</small>;
  return null;
}
