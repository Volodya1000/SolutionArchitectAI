import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Expand, X } from 'lucide-react';
import { DesignGraphs } from './design-graphs';
import { previewEdges, previewTitle, type Preview, type Edge } from './design-edges';
import { parameters } from './semantic-comparison';
import { Button } from '../../../shared/ui/button';

function EnlargedPreview({
  close,
  children,
  title,
}: {
  close: () => void;
  children: React.ReactNode;
  title: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (dialog?.showModal) dialog.showModal();
    else dialog?.setAttribute('open', '');
  }, []);
  return (
    <dialog ref={ref} className="preview-dialog" aria-label="Схема предложения" onClose={close}>
      <header>
        <strong>{title}</strong>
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

function PreviewMatrix({
  model,
  showCalls,
  edges,
}: {
  model: Preview;
  showCalls: boolean;
  edges: Edge[];
}) {
  const from = showCalls ? 'Инициатор → получатель' : 'Откуда → куда';
  const label = showCalls ? 'Вызов' : 'Поток';
  const detail = showCalls ? 'Параметры вызова' : 'Передаваемые данные';
  return (
    <div className="preview-table">
      <table>
        <thead>
          <tr>
            <th scope="col">{from}</th>
            <th scope="col">{label}</th>
            <th scope="col">{detail}</th>
          </tr>
        </thead>
        <tbody>
          {edges.map((edge) => {
            const connection = model.connections?.find((c) => c.call_key === edge.key);
            const flow = model.flows.find((f) => f.key === edge.key);
            const item = showCalls ? model.calls.find((c) => c.key === edge.key) : flow;
            return (
              <tr key={edge.key}>
                <td data-label={from}>
                  {model.name(edge.from)} → {model.name(edge.to)}
                </td>
                <td data-label={label}>
                  {item?.name}
                  <small>{item?.purpose}</small>
                </td>
                <td data-label={detail}>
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
  const label = showCalls ? 'Система или участник' : 'Набор данных';
  const role = showCalls ? 'Роль' : 'Владелец';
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
            <th scope="col">{label}</th>
            <th scope="col">{role}</th>
            <th scope="col">Назначение</th>
          </tr>
        </thead>
        <tbody>
          {(showCalls ? participants : data).map((item) => (
            <tr key={item.key}>
              <td data-label={label}>{item.name}</td>
              <td data-label={role}>{item.role}</td>
              <td data-label="Назначение">{item.purpose}</td>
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
  const title = previewTitle(model);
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
          <DesignGraphs model={model} edges={edges} calls={showCalls} />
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
      <h5>{title}</h5>
      {expanded ? (
        <EnlargedPreview title={title} close={() => setExpanded(false)}>
          {graph}
        </EnlargedPreview>
      ) : (
        graph
      )}
    </section>
  );
}
