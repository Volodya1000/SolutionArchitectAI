import { useSearchParams } from 'react-router';
import { TaskTitle } from '../../shared/api/scope/task-context';
import { useContext, useEffect, useRef, useState } from 'react';
import type { ModelView } from '../../shared/api/resources/diagrams';
import type {
  ModelInteractions,
  InteractionRow,
} from '../../shared/api/resources/model-interactions';
import type { DataFlowRow } from '../../shared/api/resources/model-data';
import { Button } from '../../shared/ui/button';
import { displayText } from '../../shared/ui/content/display-text';
import { modelName } from './model-format';
import { DataDiscussButton, DataProposal, type DataChangeContext } from './data-discussion';
import { InteractionFlows } from './interaction-tables';
import { ModelExportButton } from './model-export';

export function SelectedInteraction({
  interactions,
  edgeId,
  highlighted,
  clear,
  open,
  showFlow,
}: {
  interactions: ModelInteractions;
  edgeId: string | null;
  highlighted: boolean;
  clear: () => void;
  open: (row: InteractionRow) => void;
  showFlow: (row: DataFlowRow) => void;
}) {
  const title = useContext(TaskTitle);
  const [params] = useSearchParams();
  const discussing = params.get('talk') === edgeId;
  const region = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!edgeId || discussing) return;
    region.current?.focus({ preventScroll: true });
    region.current?.scrollIntoView({ block: 'start' });
  }, [edgeId, discussing]);
  if (!edgeId) return null;
  const row = interactions.interactions.find((item) => item.id === edgeId);
  if (!row) return <p role="alert">Взаимодействие отсутствует в выбранной редакции.</p>;
  return (
    <div
      ref={region}
      tabIndex={-1}
      className="data-selected-flow"
      role="region"
      aria-label="Выбранный вызов"
    >
      <div>
        <small>
          {title && title + ' · '}
          {interactions.source.kind === 'draft'
            ? 'Черновик №' + interactions.source.version
            : interactions.revision_label}
        </small>
        <br />
        <strong>{modelName(row.name)}</strong>
        <p>
          Вызов · {displayText(row.initiator.name)} → {displayText(row.receiver.name)}
        </p>
        <p>
          {displayText(row.interface?.name ?? 'Интерфейс не задан')} ·{' '}
          {displayText(row.protocol ?? 'Протокол не задан')}
          {row.port ? `/${displayText(row.port)}` : ''}
        </p>
        {highlighted ? (
          <small>Соответствующая стрелка вызова выделена на схеме этой редакции.</small>
        ) : (
          <p role="alert">
            Не удалось выделить стрелку в изображении этого вида. Проверьте матрицу и исходник.
          </p>
        )}
        <div className="data-detail-actions">
          <Button variant="outline" onClick={() => open(row)}>
            Свойства и основание
          </Button>
        </div>
        <details className="interaction-linked-flows">
          <summary>Связанные потоки данных ({row.flows.length})</summary>
          <InteractionFlows row={row} showFlow={showFlow} />
        </details>
      </div>
      <Button variant="ghost" onClick={clear}>
        Снять выделение
      </Button>
    </div>
  );
}

export function InteractionViewActions({
  interactions,
  view,
}: {
  interactions: ModelInteractions;
  view: ModelView;
}) {
  const [proposing, setProposing] = useState(false);
  const context: DataChangeContext = {
    subjectId: view.projection.view_id,
    source: interactions.source,
    name: view.projection.view_name,
    viewId: view.projection.view_id,
    designScope: 'interactions',
    ...(interactions.source.kind === 'draft' ? { version: interactions.source.version } : {}),
    request: `Предложи изменения взаимодействий для представления «${view.projection.view_name}». Укажи инициатора, получателя, интерфейс, протокол, порт, защиту и режим вызова. Свяжи вызов с направленными потоками данных по принятому основанию. Покажи альтернативу и сравнение; сохрани остальные принятые свойства.`,
  };
  return (
    <div className="data-view-actions">
      <div className="data-detail-actions">
        <ModelExportButton source={interactions.source} artifact="interactions" />
        <DataDiscussButton context={context} />
        <Button
          variant="outline"
          onClick={() => setProposing(!proposing)}
          aria-expanded={proposing}
        >
          Предложить изменение взаимодействий
        </Button>
      </div>
      {proposing && <DataProposal context={context} />}
    </div>
  );
}
