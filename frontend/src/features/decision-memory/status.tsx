import type { MemoryEntry } from '../../shared/api/decision-memory';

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
