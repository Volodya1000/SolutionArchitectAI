import { useEffect, useRef, useState } from 'react';
import { Expand, X } from 'lucide-react';
import type { ProposalView } from '../../../shared/api/resources/proposals';
import { Button } from '../../../shared/ui/button';

type Design = NonNullable<ProposalView['first_design']>['design'];
type Preview = Pick<Design, 'calls' | 'flows'> & {
  name: (key: string) => string;
  system?: string;
  participants?: Design['participants'];
};
type Edge = { key: string; from: string; to: string; label: string };

// Join only adjacent ends. Branches and cycles must not invent a connection.
function paths(edges: Edge[]) {
  const pending = new Set(edges);
  const starts = edges.filter((item) => !edges.some((other) => other.to === item.from));
  const result: Edge[][] = [];
  for (const start of [...starts, ...edges]) {
    if (!pending.has(start)) continue;
    const path: Edge[] = [];
    let edge: Edge | undefined = start;
    while (edge) {
      path.push(edge);
      pending.delete(edge);
      const next: string = edge.to;
      edge = edges.find((item) => pending.has(item) && item.from === next);
    }
    result.push(path);
  }
  return result;
}

function ProposalGraph({ edges, calls, model }: { edges: Edge[]; calls: boolean; model: Preview }) {
  const title = calls ? 'Предварительная схема вызовов' : 'Предварительная схема потоков';
  const node = (key: string) => {
    const kind = model.participants?.find((item) => item.key === key)?.kind;
    return (
      <div className="preview-node" data-kind={kind}>
        {model.name(key)}
      </div>
    );
  };
  return (
    <>
      <div role="img" aria-label={title} className="preview-graph" data-calls={calls}>
        <b>{model.system}</b>
        <div className="preview-paths">
          {paths(edges).map((path) => (
            <div className="preview-path" key={path[0]!.key}>
              {node(path[0]!.from)}
              {path.map((edge) => (
                <div className="preview-connection" key={edge.key}>
                  <div className="preview-arrow">
                    <span>{edge.label}</span>
                  </div>
                  {node(edge.to)}
                </div>
              ))}
            </div>
          ))}
        </div>
      </div>
      <ol className="preview-readable" aria-label={calls ? 'Вызовы' : 'Потоки данных'}>
        {edges.map((edge) => (
          <li key={edge.key}>
            {model.name(edge.from)} → {edge.label} → {model.name(edge.to)}
          </li>
        ))}
      </ol>
    </>
  );
}

function EnlargedPreview({ close, children }: { close: () => void; children: React.ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (dialog?.showModal) dialog.showModal();
    else dialog?.setAttribute('open', '');
  }, []);
  return (
    <dialog ref={ref} className="preview-dialog" aria-label="Схема предложения" onClose={close}>
      <header>
        <strong>Предпросмотр до принятия</strong>
        <Button variant="outline" type="button" onClick={close}>
          <X aria-hidden="true" size={18} /> Закрыть схему
        </Button>
      </header>
      {children}
    </dialog>
  );
}

export function DesignPreview(model: Preview) {
  const { calls, flows, name } = model;
  const [showCalls, setShowCalls] = useState(!flows.length);
  const [expanded, setExpanded] = useState(false);
  if (!calls.length && !flows.length) return null;
  const items = showCalls
    ? calls.map((c) => ({ key: c.key, from: c.caller, to: c.target, label: c.name }))
    : flows.map((f) => ({
        key: f.key,
        from: f.source,
        to: f.target,
        label: f.data.map(name).join(', ') || f.name,
      }));
  const graph = (
    <>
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
            Вызовы систем · {calls.length}
          </Button>
        )}
        {!expanded && (
          <Button type="button" variant="outline" onClick={() => setExpanded(true)}>
            <Expand size={16} aria-hidden="true" /> Развернуть схему
          </Button>
        )}
      </div>
      <ProposalGraph model={model} edges={items} calls={showCalls} />
    </>
  );
  return (
    <section aria-label="Предпросмотр связей" className="design-preview">
      <h5>Схемы до принятия</h5>
      {expanded ? (
        <EnlargedPreview close={() => setExpanded(false)}>{graph}</EnlargedPreview>
      ) : (
        graph
      )}
    </section>
  );
}
