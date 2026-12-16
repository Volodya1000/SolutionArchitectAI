import type { MitigationEvent } from '../../../shared/api/resources/mitigation-reviews';

const labels = {
  propose: 'Предложены меры',
  refine: 'Уточнены меры',
  reject: 'Меры отклонены',
  confirm: 'Меры подтверждены',
};

export function MitigationRecord({ event }: { event: MitigationEvent }) {
  const { before, content } = event.proposal;
  return (
    <article className="human-decision" aria-label={labels[event.action]}>
      <strong>
        {labels[event.action]} · редакция {event.version}
      </strong>
      <p>
        {event.author} ·{' '}
        <time dateTime={event.created_at}>
          {new Date(event.created_at).toLocaleString('ru-RU')}
        </time>
      </p>
      <p>
        Допущение №{before.decision.revision} · {before.decision.text}
      </p>
      <p>
        Риск №{before.risk.revision} · {before.risk.consequences}
      </p>
      <dl className="metadata-grid">
        <dt>До</dt>
        <dd>{before.risk.mitigation}</dd>
        <dt>После</dt>
        <dd>{content.mitigation}</dd>
        <dt>Обоснование</dt>
        <dd>{content.rationale}</dd>
        <dt>Область применения</dt>
        <dd>{content.scope}</dd>
        {event.reason && (
          <>
            <dt>Причина отказа</dt>
            <dd>{event.reason}</dd>
          </>
        )}
      </dl>
      {event.result && (
        <p>
          Сохранена редакция риска №{event.result.revision}. На момент подтверждения риск открыт.
        </p>
      )}
      <details>
        <summary>Квитанция</summary>
        <p className="version-meta">Операция · {event.operation_id}</p>
        <p className="version-meta">Предложение · {event.proposal.proposal_id}</p>
      </details>
    </article>
  );
}

export function MitigationHistory({ events }: { events: MitigationEvent[] }) {
  if (!events.length) return null;
  return (
    <details>
      <summary>История рассмотрения мер ({events.length})</summary>
      {events.map((event) => (
        <MitigationRecord key={event.operation_id} event={event} />
      ))}
    </details>
  );
}
