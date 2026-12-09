import { useTaskScope } from '../../shared/api/task-context';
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
  const scope = useTaskScope();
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
          <a
            href={scope.href(source.view_url ?? proposalSource(taskId, version, source.id))}
            target="_blank"
            rel="noreferrer"
          >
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
  const scope = useTaskScope();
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
          {evidence.context_text && (
            <>
              <h5>Полное основание</h5>
              <p className="proposal-text">{evidence.context_text}</p>
            </>
          )}
          {evidence.analysis_ref && <AnalysisEvidence reference={evidence.analysis_ref} />}
          {evidence.sources.map((source, sourceIndex) => (
            <div key={sourceIndex}>
              <blockquote>{source.quote}</blockquote>
              <a
                href={scope.href(
                  source.view_url ?? proposalSource(taskId, proposal.base_version, source.id),
                )}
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

type AnalysisRef = NonNullable<ProposalView['evidence'][number]['analysis_ref']>;
const analysisLabels: Record<AnalysisRef['kind'], string> = {
  question: 'Вопрос анализа',
  answer: 'Сохранённый ответ архитектора',
  risk: 'Риск анализа',
};
const analysisEntityLabels: Record<AnalysisRef['kind'], string> = {
  question: 'Вопрос',
  answer: 'Ответ',
  risk: 'Риск',
};
const analysisStatuses: Readonly<Record<string, string>> = {
  pending: 'ожидает проверки',
  confirmed: 'подтверждено',
  rejected: 'отклонено',
  open: 'открыт',
  answered: 'ответ сохранён',
};

function AnalysisEvidence({ reference }: { reference: AnalysisRef }) {
  return (
    <>
      <p>{analysisLabels[reference.kind]}</p>
      {reference.unverified_assumption && (
        <p className="notice error-text" role="alert">
          Допущение не подтверждено. Требуется проверка перед использованием как установленного
          факта.
        </p>
      )}
      <details>
        <summary>Сведения об основании анализа</summary>
        <AnalysisEvidenceDetails reference={reference} />
      </details>
    </>
  );
}

function AnalysisEvidenceDetails({ reference }: { reference: AnalysisRef }) {
  const scope = useTaskScope();
  return (
    <>
      <p>Анализ: {reference.run_id}</p>
      <p>Цикл анализа: {reference.cycle + 1}</p>
      <p>
        {analysisEntityLabels[reference.kind]}: {reference.id} · редакция №{reference.revision}
      </p>
      {reference.question_id && (
        <p>
          Вопрос: {reference.question_id} · редакция №{reference.question_revision ?? 'не указана'}
        </p>
      )}
      {reference.decision_id && <p>Решение: {reference.decision_id}</p>}
      <AnalysisAnswerMetadata reference={reference} />
      {reference.source_versions.map((source, index) => (
        <div key={`${source.version_id}:${index}`}>
          <a
            href={scope.href(
              `/documents?version=${encodeURIComponent(source.version_id)}&run=${encodeURIComponent(reference.run_id)}`,
            )}
          >
            Версия источника {index + 1}
          </a>
          <p>SHA-256: {source.sha256}</p>
        </div>
      ))}
    </>
  );
}

function AnalysisAnswerMetadata({ reference }: { reference: AnalysisRef }) {
  return (
    <>
      {reference.answer_kind && (
        <p>
          Тип ответа: {reference.answer_kind === 'assumption' ? 'допущение' : reference.answer_kind}
        </p>
      )}
      {reference.status && <p>Статус: {analysisStatuses[reference.status] ?? reference.status}</p>}
      {reference.author && <p>Автор: {reference.author}</p>}
      {reference.created_at && (
        <p>
          Сохранено:{' '}
          <time aria-label="Время сохранённого ответа" dateTime={reference.created_at}>
            {new Date(reference.created_at).toLocaleString('ru-RU')}
          </time>
        </p>
      )}
    </>
  );
}
