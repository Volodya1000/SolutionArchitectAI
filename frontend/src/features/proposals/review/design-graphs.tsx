import { previousEdges, type Edge, type Preview } from './design-edges';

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

type GraphModel = {
  system?: string | undefined;
  participants?: { key: string; kind: string }[] | undefined;
  name: (key: string) => string;
};

function ProposalGraph({
  edges,
  calls,
  model,
  title,
}: {
  edges: Edge[];
  calls: boolean;
  model: GraphModel;
  title: string;
}) {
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
        {model.system && <b>{model.system}</b>}
        <div className="preview-paths">
          {paths(edges).map((path) => (
            <div className="preview-path" key={path[0]!.key}>
              {node(path[0]!.from)}
              {path.map((edge) => (
                <div className="preview-connection" key={edge.key}>
                  <div className="preview-arrow">
                    <span>
                      {edge.label}
                      {edge.transport && <strong>{edge.transport}</strong>}
                    </span>
                  </div>
                  {node(edge.to)}
                </div>
              ))}
            </div>
          ))}
        </div>
      </div>
      <ol className="preview-readable" aria-label={title}>
        {edges.map((edge) => (
          <li key={edge.key}>
            {model.name(edge.from)} → {edge.label}
            {edge.transport && ' · ' + edge.transport} → {model.name(edge.to)}
          </li>
        ))}
      </ol>
    </>
  );
}

export function DesignGraphs({
  model,
  edges,
  calls,
}: {
  model: Preview;
  edges: Edge[];
  calls: boolean;
}) {
  const subject = calls ? 'вызовов' : 'потоков';
  const pair = model.comparison;
  const later = pair?.acceptedVersion ? 'редакция №' + String(pair.acceptedVersion) : null;
  const title = later ? 'Схема ' + subject + ' · ' + later : 'Предварительная схема ' + subject;
  // Saved objects are sorted by ID. Their order cannot distinguish the
  // system boundary from an external system, so compare just the links.
  const source = pair ? { name: model.name, participants: model.participants } : model;
  const current = <ProposalGraph model={source} edges={edges} calls={calls} title={title} />;
  if (!pair) return current;
  const previous = pair.previous;
  const earlier =
    previous.source === 'draft' ? 'редакция №' + String(pair.baseVersion) : 'предыдущий вариант';
  const original = previousEdges(previous, calls);
  const snapshot = {
    name: (name: string) => name,
    participants: previous.objects.map((item) => ({ key: item.name, kind: item.kind })),
  };
  return (
    <div className="compared-graphs">
      <div>
        <strong>Было · {earlier}</strong>
        {original.length ? (
          <ProposalGraph
            model={snapshot}
            calls={calls}
            edges={original}
            title={'Схема ' + subject + ' · ' + earlier}
          />
        ) : (
          <p>В предыдущем варианте таких связей нет.</p>
        )}
      </div>
      <div>
        <strong>{later ? 'Стало · ' + later : 'Предлагается'}</strong>
        {current}
      </div>
    </div>
  );
}
