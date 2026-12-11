import type {
  CheckJournal,
  ManualCoverage,
  RiskVerification,
} from '../../shared/api/resources/formal-checks';
import { Button } from '../../shared/ui/button';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { OriginalText, ReadableContent } from '../../shared/ui/content/readable-content';
import { CheckStatus } from './check-status';
import { CheckEvidence, CheckSubjects } from './check-evidence';
import { checkDate, readableCheckRevision } from './check-format';

type Evidence = Pick<
  ManualCoverage,
  | 'actor_name'
  | 'created_at'
  | 'basis'
  | 'subjects'
  | 'sources'
  | 'source_pins'
  | 'evaluated_source'
  | 'input_digest'
  | 'freshness'
>;

export function ManualCoverageRegister({
  journal,
  open,
}: {
  journal: CheckJournal;
  open: (id: string) => void;
}) {
  return (
    <section className="formal-card" aria-labelledby="formal-coverage-register-title">
      <h2 id="formal-coverage-register-title">Ручное покрытие требований</h2>
      <p className="formal-muted">
        Неформализованное условие остаётся непроверенным до отдельного решения человека с конкретной
        областью и источником.
      </p>
      {journal.requirements.length === 0 && (
        <p>В этой редакции нет требований для ручного покрытия.</p>
      )}
      {journal.requirements.map((requirement) => {
        const records = journal.manual_coverage.filter(
          (record) => record.requirement.id === requirement.id,
        );
        return (
          <article
            className="formal-check-card"
            key={requirement.id}
            aria-label={`${requirement.code ?? 'Требование'} · ${requirement.text}`}
          >
            <div className="formal-card-heading">
              <h3>
                {requirement.code ?? 'Требование'} · редакция {requirement.revision}
              </h3>
              <CheckStatus
                outcome={
                  requirement.coverage_status === 'human_confirmed'
                    ? 'human_confirmed'
                    : 'not_checked'
                }
                stale={requirement.coverage_status === 'stale'}
              />
            </div>
            <ReadableContent text={requirement.text} />
            <Button
              variant="outline"
              disabled={!journal.is_current_snapshot}
              onClick={() => open(requirement.id)}
            >
              Указать ручное покрытие
            </Button>
            {records.map((record) => (
              <HumanEvidence
                key={record.id}
                evidence={record}
                outcome={record.status}
                requirement={record.requirement}
              />
            ))}
          </article>
        );
      })}
    </section>
  );
}

export function CheckRiskRegister({
  journal,
  open,
}: {
  journal: CheckJournal;
  open: (id: string) => void;
}) {
  const statuses: Readonly<Record<string, string>> = {
    open: 'Открыт',
    closed: 'Закрыт',
    realized: 'Реализовался',
  };
  return (
    <section className="formal-card" aria-labelledby="formal-risk-register-title">
      <h2 id="formal-risk-register-title">Риски допущений</h2>
      <p className="formal-muted">
        Состояние риска в принятом анализе и проверка человеком по протоколу показаны отдельно.
        Ручное покрытие требования не подтверждает допущение.
      </p>
      {journal.risks.length === 0 && <p>В выбранной редакции рисков допущений нет.</p>}
      {journal.risks.map((risk, index) => (
        <article
          className="formal-check-card"
          key={risk.id}
          aria-label={`Риск допущения ${index + 1}`}
        >
          <h3>Риск допущения {index + 1}</h3>
          <p>
            <strong>В принятом анализе: {statuses[risk.status] ?? 'Требует сверки'}</strong>
          </p>
          <ReadableContent text={risk.consequences} />
          <p className="formal-muted">Снижение риска: {risk.mitigation}</p>
          {risk.resolution_reason && <ReadableContent text={risk.resolution_reason} />}
          <div className="formal-actions">
            <TaskLink
              to={`/questions?run=${encodeURIComponent(risk.analysis_run_id)}&questions=all#decision-${risk.decision_id}`}
            >
              Открыть допущение A-01
            </TaskLink>
            <Button
              variant="outline"
              disabled={!journal.is_current_snapshot}
              onClick={() => open(risk.id)}
            >
              Проверить допущение по протоколу
            </Button>
          </div>
          {journal.risk_verifications
            .filter((verification) => verification.risk.id === risk.id)
            .map((verification) => (
              <HumanEvidence
                key={verification.id}
                evidence={verification.evidence}
                outcome={verification.status}
                risk={verification.risk}
              />
            ))}
        </article>
      ))}
    </section>
  );
}

function HumanEvidence({
  evidence,
  outcome,
  requirement,
  risk,
}: {
  evidence: Evidence;
  outcome: string;
  requirement?: ManualCoverage['requirement'];
  risk?: RiskVerification['risk'];
}) {
  return (
    <section className="formal-audit" aria-label="Сохранённое решение человека">
      <div className="formal-actions">
        <CheckStatus outcome={outcome} stale={evidence.freshness === 'stale'} />
      </div>
      <p>
        {evidence.actor_name} · {checkDate(evidence.created_at)} ·{' '}
        {readableCheckRevision(evidence.evaluated_source)}
      </p>
      {requirement !== undefined && (
        <p className="formal-muted">Редакция покрытого требования: {requirement.revision}</p>
      )}
      <TaskLink
        to={`/checks?${new URLSearchParams({ snapshot: JSON.stringify(evidence.evaluated_source) }).toString()}`}
      >
        Открыть редакцию решения
      </TaskLink>
      <ReadableContent text={evidence.basis} />
      <CheckSubjects subjects={evidence.subjects} showRevision />
      <details>
        <summary>Источники решения</summary>
        <CheckEvidence sources={evidence.sources} />
      </details>
      <details className="formal-technical">
        <summary>Технические сведения решения</summary>
        <p>SHA-256 входов: {evidence.input_digest}</p>
        <OriginalText
          text={JSON.stringify(
            {
              source: evidence.evaluated_source,
              source_pins: evidence.source_pins,
              requirement,
              risk,
            },
            null,
            2,
          )}
          label="Закреплённое основание"
        />
      </details>
    </section>
  );
}

export function OtherHumanDecisions({ journal }: { journal: CheckJournal }) {
  const requirements = new Set(journal.requirements.map((entry) => entry.id));
  const risks = new Set(journal.risks.map((entry) => entry.id));
  const coverage = journal.manual_coverage.filter(
    (entry) => !requirements.has(entry.requirement.id),
  );
  const verifications = journal.risk_verifications.filter((entry) => !risks.has(entry.risk.id));
  if (coverage.length + verifications.length === 0) return null;
  return (
    <section className="formal-card" aria-labelledby="formal-other-decisions-title">
      <h2 id="formal-other-decisions-title">Архив ручных решений</h2>
      <p className="formal-muted">
        Требования или риски этих решений отсутствуют в текущем списке. Исходные области, основания
        и авторы сохранены. Решения не переносятся на новые условия.
      </p>
      {coverage.map((record) => (
        <article key={record.id} className="formal-check-card">
          <h3>Покрытие требования другой редакции</h3>
          <HumanEvidence
            evidence={record}
            outcome={record.status}
            requirement={record.requirement}
          />
        </article>
      ))}
      {verifications.map((record) => (
        <article key={record.id} className="formal-check-card">
          <h3>Проверка допущения другой редакции</h3>
          <HumanEvidence evidence={record.evidence} outcome={record.status} risk={record.risk} />
        </article>
      ))}
    </section>
  );
}
