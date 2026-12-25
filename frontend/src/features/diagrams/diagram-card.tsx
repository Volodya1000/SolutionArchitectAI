import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { diagramSourcesOptions } from '../../shared/api/queries/diagram-queries';
import {
  diagramError,
  diagramFile,
  diagramSourceKey,
  readDiagram,
  type DiagramView,
} from '../../shared/api/resources/diagrams';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { Button } from '../../shared/ui/button';
import { DiagramDiagnostics } from '../../shared/ui/diagrams/diagram-diagnostics';
import { DiagramViewer } from '../../shared/ui/diagrams/diagram-viewer';
import { revisionLabel } from '../../shared/ui/labels/revision-label';

export function DiagramCard({
  taskId,
  messageId,
  position,
}: {
  taskId: string;
  messageId: string;
  position?: number | undefined;
}) {
  const { key: scopeKey } = useTaskScope();
  const diagram = useQuery({
    queryKey: [...scopeKey, 'diagram', taskId, messageId],
    queryFn: () => readDiagram(taskId, messageId),
    retry: false,
  });
  if (diagram.isPending) return <p role="status">Открываем сохранённую схему…</p>;
  if (diagram.isError)
    return (
      <div role="alert">
        {diagramError(diagram.error)}{' '}
        <Button
          variant="ghost"
          onClick={() => {
            void diagram.refetch();
          }}
        >
          Повторить
        </Button>
      </div>
    );
  return <SavedDiagram diagram={diagram.data} position={position} />;
}

function SavedDiagram({
  diagram,
  position,
}: {
  diagram: DiagramView;
  position: number | undefined;
}) {
  const projection = diagram.projection;
  const src = diagramFile(diagram.task_id, diagram.message_id, 'svg');
  const revision =
    diagram.source.kind === 'draft' ? `Черновик №${diagram.source.version}` : 'Git-редакция';
  const { key } = useTaskScope();
  // Reuse the revision list loaded by the chat without fetching it once per message.
  const choices = useQuery({ ...diagramSourcesOptions(key, diagram.task_id), enabled: false });
  const label = choices.data?.find(
    (entry) => diagramSourceKey(entry.source) === diagramSourceKey(diagram.source),
  )?.label;
  const detail =
    diagram.source.kind === 'git'
      ? label && revisionLabel(label, diagram.source.sha)
      : label?.split(' · ').slice(1).join(' · ');
  return (
    <figure className="diagram-card" aria-label={`Схема: ${projection.view_name} · ${revision}`}>
      <figcaption>
        <h3>{projection.view_name}</h3>
        <p className="diagram-revision">
          <span>{revision}</span>
          {detail && <> · {detail}</>}
        </p>
        <p className="diagram-note">Структура проверена. Архитектуру согласуют отдельно.</p>
      </figcaption>
      <DiagramViewer
        compact
        previewLabel={{
          title: ['Прокрутка схемы «' + projection.view_name + '»', revision, detail]
            .filter(Boolean)
            .join(' · '),
          position,
        }}
        title={projection.view_name}
        src={src}
        puml={projection.puml}
        svgHref={src}
        pumlHref={diagramFile(diagram.task_id, diagram.message_id, 'puml')}
      />
      <Manifest diagram={diagram} />
      <DiagramDiagnostics>
        <p>
          {diagram.source.kind === 'git'
            ? `Git SHA: ${diagram.source.sha}`
            : `Черновик №${diagram.source.version} · SHA-256 снимка: ${diagram.source.digest}`}
        </p>
        <p>Вид: {projection.view_id}</p>
        <p>SHA-256 модели: {diagram.model_digest}</p>
        <p>SHA-256 SVG: {diagram.svg_digest}</p>
        <p>Профиль: {projection.profile}. Автоматическая компоновка.</p>
        <Identifiers diagram={diagram} />
      </DiagramDiagnostics>
    </figure>
  );
}

function Manifest({ diagram }: { diagram: DiagramView }) {
  const [search, setSearch] = useState('');
  const { nodes, edges } = diagram.projection;
  const matches = (entry: (typeof nodes)[number] | (typeof edges)[number]) =>
    `${entry.marker} ${entry.name} ${entry.label} ${entry.entity_id} ${entry.instance_id}`
      .toLocaleLowerCase()
      .includes(search.toLocaleLowerCase());
  return (
    <details className="diagram-manifest">
      <summary>
        Объекты и отношения ({nodes.length} / {edges.length})
      </summary>
      <label>
        Найти объект или отношение
        <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} />
      </label>
      <ul>
        {nodes.filter(matches).map((node) => (
          <li key={node.instance_id}>
            <strong>{node.name}</strong>
            {node.label !== node.name && <span> · Локальная подпись: {node.label}</span>}
          </li>
        ))}
      </ul>
      <ul>
        {edges.filter(matches).map((edge) => (
          <li key={edge.instance_id}>
            <strong>{edge.name}</strong>
            {edge.label !== edge.name && <span> · Локальная подпись: {edge.label}</span>}
            <div>
              {relationshipLabel(edge.kind)}:{' '}
              {nodes.find((node) => node.entity_id === edge.source_id)?.name} →{' '}
              {nodes.find((node) => node.entity_id === edge.target_id)?.name}
            </div>
          </li>
        ))}
      </ul>
    </details>
  );
}

function Identifiers({ diagram }: { diagram: DiagramView }) {
  const { nodes, edges } = diagram.projection;
  return (
    <ul className="diagram-manifest">
      {[...nodes, ...edges].map((entry) => (
        <li key={entry.marker}>
          <strong>
            {entry.marker} · {entry.name}
          </strong>
          <div>
            {'source_id' in entry ? 'Отношение' : 'Объект'} · <code>{entry.entity_id}</code>
          </div>
          <div>
            Экземпляр · <code>{entry.instance_id}</code>
          </div>
          {'source_id' in entry && (
            <>
              <div>
                Концы объектов ·{' '}
                <code>
                  {entry.source_id} → {entry.target_id}
                </code>
              </div>
              <div>
                Концы в виде ·{' '}
                <code>
                  {entry.source_node_id} → {entry.target_node_id}
                </code>
              </div>
            </>
          )}
        </li>
      ))}
    </ul>
  );
}

function relationshipLabel(kind: DiagramView['projection']['edges'][number]['kind']): string {
  const labels: Readonly<Record<typeof kind, string>> = {
    data_flow: 'Передача данных',
    interaction: 'Инициатор → получатель',
    association: 'Связь объектов',
  };
  return labels[kind];
}
