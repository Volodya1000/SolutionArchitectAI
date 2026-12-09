import { useQuery } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { Maximize2, RotateCcw, ZoomIn, ZoomOut } from 'lucide-react';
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
  const dialog = useRef<HTMLDialogElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const zoomCanvas = useRef<HTMLDivElement>(null);
  const [zoom, setZoom] = useState(100);
  const [imageError, setImageError] = useState(false);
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
      <div className="diagram-canvas">
        <img
          src={src}
          alt={`Схема «${projection.view_name}». Объекты и отношения перечислены ниже.`}
          onError={() => setImageError(true)}
        />
      </div>
      {imageError && (
        <p role="alert">Изображение этой редакции недоступно. Текущая модель не подставляется.</p>
      )}
      <div className="diagram-actions">
        <Button variant="outline" onClick={() => dialog.current?.showModal()}>
          <Maximize2 size={16} aria-hidden="true" /> Развернуть схему
        </Button>
        <a
          className="button button-outline"
          href={diagramFile(diagram.task_id, diagram.message_id, 'puml')}
          download
        >
          Скачать .puml
        </a>
        <a className="button button-outline" href={src} download>
          Скачать SVG
        </a>
      </div>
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
      <dialog
        ref={dialog}
        className="diagram-dialog"
        aria-label={`Увеличенная схема: ${projection.view_name}`}
        onKeyDown={(event) => {
          if (event.key !== 'Tab') return;
          if (event.shiftKey && event.target === closeButton.current) {
            event.preventDefault();
            zoomCanvas.current?.focus();
          }
          if (!event.shiftKey && event.target === zoomCanvas.current) {
            event.preventDefault();
            closeButton.current?.focus();
          }
        }}
      >
        <div className="diagram-actions">
          <Button ref={closeButton} variant="outline" onClick={() => dialog.current?.close()}>
            Закрыть схему
          </Button>
          <Button
            variant="outline"
            aria-label="Уменьшить масштаб"
            disabled={zoom <= 50}
            onClick={() => setZoom((value) => Math.max(50, value - 25))}
          >
            <ZoomOut size={18} aria-hidden="true" />
          </Button>
          <output aria-live="polite" aria-label="Текущий масштаб">
            {zoom}%
          </output>
          <Button
            variant="outline"
            aria-label="Увеличить масштаб"
            disabled={zoom >= 300}
            onClick={() => setZoom((value) => Math.min(300, value + 25))}
          >
            <ZoomIn size={18} aria-hidden="true" />
          </Button>
          <Button variant="outline" onClick={() => setZoom(100)}>
            <RotateCcw size={16} aria-hidden="true" /> Сбросить масштаб
          </Button>
          <label>
            Масштаб
            <input
              aria-label="Масштаб схемы"
              type="range"
              min="50"
              max="300"
              step="25"
              value={zoom}
              onChange={(event) => setZoom(Number(event.target.value))}
            />
          </label>
        </div>
        <h3>{projection.view_name}</h3>
        <p className="diagram-revision">{revision}</p>
        <div
          ref={zoomCanvas}
          className="diagram-zoom-canvas"
          role="region"
          aria-label="Прокрутка увеличенной схемы"
          // Keyboard users need a focus target to scroll the enlarged SVG (WCAG 2.1.1).
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
          tabIndex={0}
        >
          <img
            src={src}
            alt={projection.view_name}
            style={{ width: `${zoom}%`, maxWidth: 'none' }}
          />
        </div>
      </dialog>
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
