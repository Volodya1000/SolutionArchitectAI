import type { MemoryEntry } from '../../shared/api/resources/decision-memory';
import { locatorText } from '../../shared/api/resources/documents';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { allSources } from './decision-display';

export function OriginalDecision({ entry }: { entry: MemoryEntry }) {
  return (
    <details className="memory-original" aria-label="Исходная запись">
      <summary>Исходная запись и история</summary>
      <div className="memory-original-content">
        {entry.origin && (
          <TaskLink to={`/proposals/${entry.origin.proposal_id}`}>Открыть предложение</TaskLink>
        )}
        <RecordedChoice entry={entry} />
        <OriginalField title="Альтернатива — дословно" text={entry.decision.alternative} />
        {entry.requirements.map((item) => (
          <section key={item.id}>
            <h3>Требование {item.code}</h3>
            {item.normalized_text === item.original_text ? (
              <OriginalField
                title="Принятая и исходная формулировки совпадают"
                text={item.original_text}
              />
            ) : (
              <>
                <OriginalField title="Принятая формулировка" text={item.normalized_text} />
                <OriginalField title="Исходная формулировка" text={item.original_text} />
              </>
            )}
          </section>
        ))}
        {entry.rules.map((item) => (
          <section key={item.id}>
            <h3>Правило {item.code}</h3>
            <p>{item.summary}</p>
            <pre>{item.text}</pre>
          </section>
        ))}
        {entry.decision.migration_note && <p>{entry.decision.migration_note}</p>}
        <OriginalMetadata entry={entry} />
      </div>
    </details>
  );
}

function OriginalMetadata({ entry }: { entry: MemoryEntry }) {
  return (
    <details>
      <summary>Идентификаторы, версии и исходные фрагменты</summary>
      <div className="memory-original-content">
        {[...entry.requirements, ...entry.rules].map((item) => (
          <p key={item.id}>
            {item.code} · редакция {item.revision} · {item.id}
          </p>
        ))}
        {allSources(entry).map((source) => (
          <section key={source.id}>
            <h3>{source.original_name || source.path || 'Источник'}</h3>
            <pre>{source.quote}</pre>
            <dl>
              <dt>Раздел</dt>
              <dd>{source.section}</dd>
              {source.locator && (
                <>
                  <dt>Место в документе</dt>
                  <dd>{locatorText(source.locator)}</dd>
                </>
              )}
              {source.fragment_id && (
                <>
                  <dt>Фрагмент</dt>
                  <dd>{source.fragment_id}</dd>
                </>
              )}
              <dt>Версия</dt>
              <dd>{source.version_id}</dd>
              <dt>SHA-256</dt>
              <dd>{source.sha256}</dd>
            </dl>
          </section>
        ))}
        <dl>
          <dt>Идентификатор решения</dt>
          <dd>{entry.decision.id}</dd>
          <dt>Редакция решения</dt>
          <dd>{entry.decision.revision}</dd>
        </dl>
        {entry.missing_links.length > 0 && (
          <p>Отсутствующие связи: {entry.missing_links.join(', ')}</p>
        )}
      </div>
    </details>
  );
}

function RecordedChoice({ entry }: { entry: MemoryEntry }) {
  const { proposal } = entry.decision;
  if (proposal === entry.rationale)
    return <OriginalField title="Решение и обоснование совпадают" text={proposal} />;
  const included = entry.rationale && proposal.endsWith('\n' + entry.rationale);
  return (
    <>
      <OriginalField title="Решение — дословно" text={proposal} />
      {included ? (
        <p>Обоснование уже приведено в конце решения.</p>
      ) : (
        <OriginalField title="Обоснование — дословно" text={entry.rationale} />
      )}
    </>
  );
}

function OriginalField({ title, text }: { title: string; text: string }) {
  return text ? (
    <section>
      <h3>{title}</h3>
      <pre>{text}</pre>
    </section>
  ) : null;
}
