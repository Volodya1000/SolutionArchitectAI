import { Check, CircleDashed, CircleMinus, TriangleAlert } from 'lucide-react';
import { checkOutcomeName, checkOutcomeTone } from './check-format';

export function CheckStatus({ outcome, stale = false }: { outcome: string; stale?: boolean }) {
  const tone = checkOutcomeTone(outcome);
  const Icon =
    outcome === 'violation'
      ? TriangleAlert
      : outcome === 'not_applicable'
        ? CircleMinus
        : tone === 'success'
          ? Check
          : CircleDashed;
  return (
    <>
      <span className={`formal-status formal-status-${stale ? 'neutral' : tone}`}>
        <Icon size={14} aria-hidden="true" />
        {checkOutcomeName(outcome)}
      </span>
      {stale && <span className="formal-status formal-status-warning">Основание устарело</span>}
    </>
  );
}
