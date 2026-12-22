import { useState } from 'react';
import type { ProposalView } from '../../../shared/api/resources/proposals';
import { Button } from '../../../shared/ui/button';

type Design = NonNullable<ProposalView['first_design']>['design'];
type Preview = Pick<Design, 'calls' | 'flows'> & { name: (key: string) => string };

export function DesignPreview({ calls, flows, name }: Preview) {
  const [showCalls, setShowCalls] = useState(!flows.length);
  if (!calls.length && !flows.length) return null;
  const items = showCalls
    ? calls.map((c) => ({ key: c.key, from: c.caller, to: c.target, label: c.name }))
    : flows.map((f) => ({
        key: f.key,
        from: f.source,
        to: f.target,
        label: f.data.map(name).join(', ') || f.name,
      }));
  return (
    <section aria-label="Предпросмотр связей" className="design-preview">
      <h5>Связи в предложении</h5>
      <div className="proposal-action-buttons">
        {flows.length > 0 && (
          <Button
            type="button"
            variant="outline"
            aria-pressed={!showCalls}
            onClick={() => setShowCalls(false)}
          >
            Потоки данных · {flows.length}
          </Button>
        )}
        {calls.length > 0 && (
          <Button
            type="button"
            variant="outline"
            aria-pressed={showCalls}
            onClick={() => setShowCalls(true)}
          >
            Вызовы · {calls.length}
          </Button>
        )}
      </div>
      <ol aria-label={showCalls ? 'Вызовы' : 'Потоки данных'}>
        {items.map((item) => (
          <li key={item.key}>
            <strong>{name(item.from)}</strong>
            <span>
              {item.label}
              <span aria-hidden="true"> →</span>
            </span>
            <strong>{name(item.to)}</strong>
          </li>
        ))}
      </ol>
    </section>
  );
}
