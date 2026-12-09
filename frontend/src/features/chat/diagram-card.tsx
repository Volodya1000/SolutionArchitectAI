import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { DiagramViewer } from '../../shared/ui/diagram-viewer';
import { useTaskScope } from '../../shared/api/task-context';
import {
  diagramError,
  diagramFile,
  readDiagram,
  type DiagramView,
} from '../../shared/api/diagrams';
import { Button } from '../../shared/ui/button';

export function DiagramCard({ taskId, messageId }: { taskId: string; messageId: string }) {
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
  return <SavedDiagram diagram={diagram.data} />;
}

function SavedDiagram({ diagram }: { diagram: DiagramView }) {
  const projection = diagram.projection;
  const src = diagramFile(diagram.task_id, diagram.message_id, 'svg');
  const revision =
    diagram.source.kind === 'draft'
      ? `Черновик №${diagram.source.version}`
      : `Git-версия · ${diagram.source.sha.slice(0, 8)}`;
  return (
    <figure className="diagram-card" aria-label={`Схема: ${projection.view_name} · ${revision}`}>
      <figcaption>
        <h3>{projection.view_name}</h3>
        <p className="diagram-revision">{revision}</p>
      </figcaption>
      <DiagramViewer
        compact
        title={projection.view_name}
        src={src}
        puml={projection.puml}
        svgHref={src}
        pumlHref={diagramFile(diagram.task_id, diagram.message_id, 'puml')}
      />
      <details>
        <summary>Технические сведения</summary>
        <p>
          {diagram.source.kind === 'git'
            ? `Git SHA: ${diagram.source.sha}`
            : `Черновик №${diagram.source.version} · SHA-256 снимка: ${diagram.source.digest}`}
        </p>
        <p>Вид: {projection.view_id}</p>
        <p>SHA-256 модели: {diagram.model_digest}</p>
        <p>SHA-256 SVG: {diagram.svg_digest}</p>
        <p>Профиль: {projection.profile}. Автоматическая компоновка.</p>
        <p className="diagram-note">
          Структура проверена. Это проверка целостности модели, а не согласование архитектуры
          человеком. Согласование выбранной редакции — отдельное действие.
        </p>
      </details>
      <Manifest diagram={diagram} />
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
            <strong>
              {node.marker}: {node.name}
            </strong>
            {node.label !== node.name && <span> · Локальная подпись: {node.label}</span>}
            <div>
              Объект: <code>{node.entity_id}</code>
            </div>
            <div>
              Экземпляр в виде: <code>{node.instance_id}</code>
            </div>
          </li>
        ))}
      </ul>
      <ul>
        {edges.filter(matches).map((edge) => (
          <li key={edge.instance_id}>
            <strong>
              {edge.marker}: {edge.name}
            </strong>
            {edge.label !== edge.name && <span> · Локальная подпись: {edge.label}</span>}
            <div>
              {relationshipLabel(edge.kind)}:{' '}
              {nodes.find((node) => node.entity_id === edge.source_id)?.name} →{' '}
              {nodes.find((node) => node.entity_id === edge.target_id)?.name}
            </div>
            <div>
              Отношение: <code>{edge.entity_id}</code>
            </div>
            <div>
              Экземпляр: <code>{edge.instance_id}</code>
            </div>
            <div>
              Концы объектов:{' '}
              <code>
                {edge.source_id} → {edge.target_id}
              </code>
            </div>
            <div>
              Концы в виде:{' '}
              <code>
                {edge.source_node_id} → {edge.target_node_id}
              </code>
            </div>
          </li>
        ))}
      </ul>
    </details>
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
