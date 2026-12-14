import { useSearchParams } from 'react-router';
import { TaskTitle } from '../../shared/api/scope/task-context';
import { useContext, useEffect, useRef, useState } from 'react';
import type { ModelView } from '../../shared/api/resources/diagrams';
import type { ModelData } from '../../shared/api/resources/model-data';
import { Button } from '../../shared/ui/button';
import { modelName } from './model-format';
import { displayText } from '../../shared/ui/content/display-text';
import { DataDiscussButton, DataProposal, type DataChangeContext } from './data-discussion';
import { ModelExportButton } from './model-export';

export function SelectedFlow({
  data,
  edgeId,
  highlighted,
  clear,
  open,
}: {
  data: ModelData;
  edgeId: string | null;
  highlighted: boolean;
  clear: () => void;
  open: () => void;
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
  const flow = data.flows.find((item) => item.id === edgeId);
  if (!flow) return <p role="alert">Поток отсутствует в выбранной редакции.</p>;
  return (
    <div
      ref={region}
      tabIndex={-1}
      className="data-selected-flow"
      role="region"
      aria-label="Выбранный поток"
    >
      <div>
        <small>
          {title && title + ' · '}
          {data.source.kind === 'draft' ? 'Черновик №' + data.source.version : data.revision_label}
        </small>
        <br />
        <strong>{modelName(flow.name)}</strong>
        <p>
          Данные · {displayText(flow.source.name)} → {displayText(flow.target.name)}
        </p>
        <p className="data-muted">
          {flow.data_sets.map((item) => displayText(item.name)).join(', ')}
        </p>
        {highlighted ? (
          <small>Соответствующая стрелка выделена на схеме этой редакции.</small>
        ) : (
          <p role="alert">
            Не удалось выделить стрелку в изображении этого вида. Проверьте матрицу и исходник.
          </p>
        )}
        <div className="data-detail-actions">
          <Button variant="outline" onClick={open}>
            Свойства и основание
          </Button>
        </div>
      </div>
      <Button variant="ghost" onClick={clear}>
        Снять выделение
      </Button>
    </div>
  );
}

export function DataViewActions({ data, view }: { data: ModelData; view: ModelView }) {
  const [proposing, setProposing] = useState(false);
  const context: DataChangeContext = {
    subjectId: view.projection.view_id,
    source: data.source,
    name: view.projection.view_name,
    viewId: view.projection.view_id,
    ...(data.source.kind === 'draft' ? { version: data.source.version } : {}),
    request: `Предложи изменения данных и потоков для представления «${view.projection.view_name}». Опиши наборы, классификацию, хранение, периодичность и доступ по принятому основанию. Покажи альтернативу и сравнение; сохрани ранее принятые свойства других потоков.`,
  };
  return (
    <div className="data-view-actions">
      <div className="data-detail-actions">
        <ModelExportButton source={data.source} artifact="data" />
        <DataDiscussButton context={context} />
        <Button
          variant="outline"
          onClick={() => setProposing(!proposing)}
          aria-expanded={proposing}
        >
          Предложить изменение данных и потоков
        </Button>
      </div>
      {proposing && <DataProposal context={context} />}
    </div>
  );
}
