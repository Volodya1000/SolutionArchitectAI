import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Expand, X } from 'lucide-react';
import type { ProposalView } from '../../../shared/api/resources/proposals';
import { parameters } from './semantic-comparison';
import { Button } from '../../../shared/ui/button';

type Design = NonNullable<ProposalView['first_design']>['design'];
type Preview = Pick<Design, 'calls' | 'flows'> & {
  name: (key: string) => string;
  system?: string;
  participants?: Design['participants'];
  datasets?: Design['datasets'];
  connections?: NonNullable<ProposalView['first_design']>['connections'];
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

type Presentation = 'Диаграмма' | 'Матрица связей' | 'Каталог объектов';
const presentations: Presentation[] = ['Диаграмма', 'Матрица связей', 'Каталог объектов'];

function previewEdges(model: Preview, showCalls: boolean): Edge[] {
  const { calls, flows, name } = model;
  if (showCalls)
    return calls.map((c) => ({ key: c.key, from: c.caller, to: c.target, label: c.name }));
  return flows.map((f) => {
    const payload = f.data.map(name).join(', ');
    const label = !payload || f.name.includes(payload) ? f.name : f.name + ' · ' + payload;
    return { key: f.key, from: f.source, to: f.target, label };
  });
}
function PreviewMatrix({
  model,
  showCalls,
  edges,
}: {
  model: Preview;
  showCalls: boolean;
  edges: Edge[];
}) {
  return (
    <div className="preview-table">
      <table>
        <thead>
          <tr>
            <th>{showCalls ? 'Инициатор → получатель' : 'Откуда → куда'}</th>
            <th>{showCalls ? 'Вызов' : 'Поток'}</th>
            <th>{showCalls ? 'Параметры вызова' : 'Передаваемые данные'}</th>
          </tr>
        </thead>
        <tbody>
          {edges.map((edge) => {
            const connection = model.connections?.find((c) => c.call_key === edge.key);
            const flow = model.flows.find((f) => f.key === edge.key);
            const item = showCalls ? model.calls.find((c) => c.key === edge.key) : flow;
            return (
              <tr key={edge.key}>
                <td>
                  {model.name(edge.from)} → {model.name(edge.to)}
                </td>
                <td>
                  {item?.name}
                  <small>{item?.purpose}</small>
                </td>
                <td>
                  {showCalls
                    ? parameters(connection).join(' · ') ||
                      'В источнике не удалось подтвердить параметры'
                    : flow?.data.map(model.name).join(', ')}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
function PreviewCatalog({ model, showCalls }: { model: Preview; showCalls: boolean }) {
  const participants = (model.participants ?? []).map((p) => ({
    key: p.key,
    name: p.name,
    purpose: p.purpose,
    role: { external: 'Внешняя система', component: 'Компонент', actor: 'Участник' }[p.kind],
  }));
  const data = (model.datasets ?? []).map((item) => ({
    key: item.key,
    name: item.name,
    purpose: item.purpose,
    role: 'Владелец · ' + model.name(item.owner),
  }));
  return (
    <div className="preview-table">
      <table>
        <thead>
          <tr>
            <th>{showCalls ? 'Система или участник' : 'Набор данных'}</th>
            <th>{showCalls ? 'Роль' : 'Владелец'}</th>
            <th>Назначение</th>
          </tr>
        </thead>
        <tbody>
          {(showCalls ? participants : data).map((item) => (
            <tr key={item.key}>
              <td>{item.name}</td>
              <td>{item.role}</td>
              <td>{item.purpose}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
// The dialog replaces the inline controls. Its trigger may no longer exist
// when the reviewer closes it after switching to the table or catalog.
function usePreviewFocus(expanded: boolean) {
  const target = useRef<HTMLButtonElement>(null);
  const wasExpanded = useRef(false);
  useLayoutEffect(() => {
    if (wasExpanded.current && !expanded) target.current?.focus();
    wasExpanded.current = expanded;
  }, [expanded]);
  return target;
}

export function DesignPreview(model: Preview) {
  const { calls, flows } = model;
  const [showCalls, setShowCalls] = useState(!flows.length);
  const [expanded, setExpanded] = useState(false);
  const returnFocus = usePreviewFocus(expanded);
  const [display, setDisplay] = useState<Presentation>('Диаграмма');
  if (calls.length + flows.length === 0) return null;
  const edges = previewEdges(model, showCalls);
  const graph = (
    <>
      <div className="preview-choices" role="group" aria-label="Что показать">
        <span>Что показать</span>
        {flows.length > 0 && (
          <Button
            type="button"
            variant="outline"
            aria-pressed={!showCalls}
            onClick={() => setShowCalls(false)}
          >
            Данные и потоки
          </Button>
        )}
        {calls.length > 0 && (
          <Button
            type="button"
            variant="outline"
            aria-pressed={showCalls}
            onClick={() => setShowCalls(true)}
          >
            Системы и вызовы
          </Button>
        )}
      </div>
      <div className="preview-choices" role="group" aria-label="Как показать">
        <span>Как показать</span>
        {presentations
          .filter(
            (mode) => mode !== 'Каталог объектов' || Boolean(model.datasets && model.participants),
          )
          .map((mode) => (
            <Button
              type="button"
              key={mode}
              ref={mode === display && mode !== 'Диаграмма' ? returnFocus : undefined}
              variant="outline"
              aria-pressed={mode === display}
              onClick={() => setDisplay(mode)}
            >
              {mode}
            </Button>
          ))}
      </div>
      {display === 'Диаграмма' && (
        <>
          <div className="preview-action">
            {!expanded && (
              <Button
                ref={returnFocus}
                type="button"
                variant="outline"
                onClick={() => setExpanded(true)}
              >
                <Expand size={16} aria-hidden="true" /> Развернуть схему
              </Button>
            )}
          </div>
          <ProposalGraph model={model} edges={edges} calls={showCalls} />
          <p>
            {showCalls
              ? 'Стрелка ведёт от инициатора к получателю вызова.'
              : 'Стрелка показывает направление передачи данных. Ответ может идти в обратную сторону относительно вызова.'}
          </p>
        </>
      )}
      {display === 'Матрица связей' && (
        <PreviewMatrix model={model} showCalls={showCalls} edges={edges} />
      )}
      {display === 'Каталог объектов' && <PreviewCatalog model={model} showCalls={showCalls} />}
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
