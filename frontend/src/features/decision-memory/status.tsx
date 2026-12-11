import type { MemoryEntry } from '../../shared/api/resources/decision-memory';

const labels = {
  proposed: 'Гипотеза · не принята',
  accepted: 'Принято',
  rejected: 'Отклонено',
  superseded: 'Заменено',
} as const;

export function DecisionStatus({ entry }: { entry: MemoryEntry }) {
  const { decision } = entry;
  return (
    <div className="memory-badges">
      <span className={`memory-status memory-status-${decision.status}`}>
        {labels[decision.status]}
      </span>
      {decision.status === 'accepted' && !entry.applicable && (
        <span className="memory-status memory-status-stale">Требует пересмотра</span>
      )}
    </div>
  );
}

export function DecisionMeta({ entry }: { entry: MemoryEntry }) {
  const { origin } = entry;
  return (
    <div className="decision-meta">
      <DecisionStatus entry={entry} />
      <span>{origin?.actor_name ?? entry.decision.provenance.author}</span>
      {origin && (
        <time dateTime={origin.decided_at}>
          {new Date(origin.decided_at).toLocaleString('ru-RU', {
            day: 'numeric',
            month: 'short',
            year: 'numeric',
            hour: '2-digit',
            minute: '2-digit',
          })}
        </time>
      )}
    </div>
  );
}
