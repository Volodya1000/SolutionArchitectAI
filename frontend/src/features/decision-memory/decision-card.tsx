import { FileText, MessageSquare } from 'lucide-react';
import type { MemoryEntry } from '../../shared/api/decision-memory';
import { useTaskScope } from '../../shared/api/task-context';
import { TaskLink } from '../../shared/ui/task-link';
import { DiscussButton } from '../clarifications';
import { DecisionStatus } from './status';
import { memoryReturnQuery } from './memory-address';

export function DecisionCard({
  entry,
  version,
  chatId,
}: {
  entry: MemoryEntry;
  version: number;
  chatId: string | undefined;
}) {
  const { decision, origin } = entry;
  const query = memoryReturnQuery(decision.id, version, chatId);
  return (
    <article className="memory-panel decision-card" aria-labelledby="decision-title">
      <div className="memory-card-badges">
        <span className="memory-tag">Редакция решения {decision.revision}</span>
        <span className="memory-tag">Черновик №{version}</span>
        <DecisionStatus entry={entry} />
      </div>
      <h2 id="decision-title">{entry.display_title}</h2>
      {decision.status === 'proposed' && (
        <p className="memory-warning">
          Это гипотеза. Архитектор ещё не принял её как основание решения.
        </p>
      )}
      <dl className="memory-facts">
        <dt>Причина</dt>
        <dd>{entry.rationale || 'Причина выбора не записана.'}</dd>
        <dt>Автор решения</dt>
        <dd>{origin?.actor_name ?? decision.provenance.author}</dd>
        <dt>Редакция</dt>
        <dd>
          Черновик №{version}
          {origin && (
            <>
              {' '}
              ·{' '}
              <time dateTime={origin.decided_at}>
                {new Date(origin.decided_at).toLocaleString('ru-RU')}
              </time>
            </>
          )}
        </dd>
        <dt>Существенная альтернатива</dt>
        <dd>{decision.alternative || 'Альтернатива не записана.'}</dd>
      </dl>
      {origin ? (
        <div className="memory-actions">
          <TaskLink
            className="button button-outline"
            to={`/chats/${origin.chat_id}?${query.toString()}#message-${origin.message_id}`}
          >
            <MessageSquare size={16} aria-hidden="true" /> Исходное обсуждение и сообщение
          </TaskLink>
          <TaskLink to={`/proposals/${origin.proposal_id}`}>Исходное предложение</TaskLink>
        </div>
      ) : (
        <div className="memory-warning">
          <strong>Исходное сообщение не связано</strong>
          <p>
            Сохранена история решения этой редакции. В старой записи нет проверенной ссылки на
            сообщение; доступные основания показаны ниже.
          </p>
          <TaskLink to="/chats?state=closed">Открыть историю обсуждений</TaskLink>
        </div>
      )}
      <DecisionGrounds entry={entry} version={version} chatId={chatId} />
      <DiscussButton subject={{ kind: 'decision', decision_id: decision.id, version }} />
      <details className="memory-technical">
        <summary>Технические сведения решения</summary>
        <p>ID решения: {decision.id}</p>
        <p>Исходная формулировка: {decision.proposal}</p>
        {decision.migration_note && <p>{decision.migration_note}</p>}
        {entry.missing_links.length > 0 && (
          <p>Отсутствующие связи: {entry.missing_links.join(', ')}</p>
        )}
      </details>
    </article>
  );
}

function DecisionGrounds({
  entry,
  version,
  chatId,
}: {
  entry: MemoryEntry;
  version: number;
  chatId: string | undefined;
}) {
  return (
    <section className="memory-grounds" aria-label="Требования, правила и источники решения">
      <h3>Закреплённые основания</h3>
      {entry.requirements.map((requirement) => (
        <section className="memory-ground" key={requirement.id}>
          <h4>
            {requirement.code ?? 'Требование'}{' '}
            <span className="memory-muted">· редакция {requirement.revision}</span>
          </h4>
          <p>{requirement.normalized_text}</p>
          {requirement.evidence.map((source) => (
            <MemorySource
              key={source.id}
              source={source}
              version={version}
              decisionId={entry.decision.id}
              chatId={chatId}
              label={requirement.code ?? 'Требование'}
            />
          ))}
        </section>
      ))}
      {entry.rules.map((rule) => (
        <section className="memory-ground" key={rule.id}>
          <h4>
            {rule.code ?? 'Правило'} · {rule.summary}
          </h4>
          <p>{rule.text}</p>
          {rule.evidence.map((source) => (
            <MemorySource
              key={source.id}
              source={source}
              version={version}
              decisionId={entry.decision.id}
              chatId={chatId}
              label={rule.code ?? 'Правило'}
            />
          ))}
        </section>
      ))}
      <AdditionalSources entry={entry} version={version} chatId={chatId} />
      {entry.requirements.length === 0 &&
        entry.rules.length === 0 &&
        entry.sources.length === 0 && (
          <p className="memory-muted">Связанные требования, правила и источники не записаны.</p>
        )}
    </section>
  );
}

function AdditionalSources({
  entry,
  version,
  chatId,
}: {
  entry: MemoryEntry;
  version: number;
  chatId: string | undefined;
}) {
  const linked = new Set(
    [
      ...entry.requirements.flatMap((requirement) => requirement.evidence),
      ...entry.rules.flatMap((rule) => rule.evidence),
    ].map((source) => source.id),
  );
  return entry.sources
    .filter((source) => !linked.has(source.id))
    .map((source) => (
      <MemorySource
        key={source.id}
        source={source}
        version={version}
        decisionId={entry.decision.id}
        chatId={chatId}
        label="Источник"
      />
    ));
}

function MemorySource({
  source,
  version,
  decisionId,
  chatId,
  label,
}: {
  source: MemoryEntry['sources'][number];
  version: number;
  decisionId: string;
  chatId: string | undefined;
  label: string;
}) {
  const scope = useTaskScope();
  const query = memoryReturnQuery(decisionId, version, chatId);
  query.set('version', source.version_id);
  if (source.fragment_id) query.set('fragment', source.fragment_id);
  const addressable = Boolean(source.version_id && source.fragment_id);
  return (
    <div className="memory-source">
      {source.quote ? (
        <blockquote>{source.quote}</blockquote>
      ) : (
        <p className="memory-muted">Текст цитаты не сохранён.</p>
      )}
      {addressable ? (
        <TaskLink to={`/documents?${query.toString()}`}>
          <FileText size={15} aria-hidden="true" />
          {label} · {source.original_name ?? source.path ?? 'Закреплённый источник'} ·{' '}
          {source.section}
        </TaskLink>
      ) : (
        <>
          <p className="memory-muted">Адресуемый фрагмент не сохранён.</p>
          <a
            href={scope.url(
              `/architecture-draft/revisions/${String(version)}/sources/${source.id}/content`,
            )}
          >
            Скачать закреплённый источник
          </a>
        </>
      )}
      {source.evidence_status && source.evidence_status !== 'verified' && (
        <p className="memory-warning">Цитата не подтверждена исходным текстом.</p>
      )}
      <details className="memory-technical">
        <summary>Сведения источника</summary>
        <p>Версия: {source.version_id}</p>
        <p>SHA-256: {source.sha256}</p>
        <p>Раздел: {source.section ?? 'не указан'}</p>
      </details>
    </div>
  );
}
