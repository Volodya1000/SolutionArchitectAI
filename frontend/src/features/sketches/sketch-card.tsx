import { useState } from 'react';
import { startProposalSchema } from '../../shared/api/resources/proposals';
import { useSavedSketch } from '../../shared/api/queries/sketch-queries';
import {
  sketchCommandSchema,
  sketchError,
  sketchFile,
  sketchKinds,
  type SketchView,
} from '../../shared/api/resources/sketches';
import { readStoredCommand } from '../../shared/storage/stored-command';
import { Button } from '../../shared/ui/button';
import { DiagramComparison } from '../../shared/ui/diagrams/diagram-comparison';
import { DiagramDiagnostics } from '../../shared/ui/diagrams/diagram-diagnostics';
import { DiagramViewer } from '../../shared/ui/diagrams/diagram-viewer';
import { proposalCommandKey, ProposalForm } from '../proposals';
import { SketchForm } from './sketch-picker';
import { sketchCommandKey } from './use-sketch-command';

export function SketchCard({
  taskId,
  sketchId,
  readOnly = false,
  position,
}: {
  taskId: string;
  sketchId: string;
  readOnly?: boolean;
  position?: number | undefined;
}) {
  const sketch = useSavedSketch(taskId, sketchId);
  if (sketch.isPending) return <p role="status">Открываем сохранённый эскиз…</p>;
  if (sketch.isError)
    return (
      <div role="alert">
        <p>{sketchError(sketch.error)}</p>
        <Button
          variant="ghost"
          onClick={() => {
            void sketch.refetch();
          }}
        >
          Повторить загрузку эскиза
        </Button>
      </div>
    );
  return <SavedSketch sketch={sketch.data} readOnly={readOnly} position={position} />;
}

function SavedSketch({
  sketch,
  readOnly,
  position,
}: {
  sketch: SketchView;
  readOnly: boolean;
  position: number | undefined;
}) {
  const [editing, setEditing] = useState(() =>
    Boolean(
      readStoredCommand(
        sketchCommandKey(sketch.task_id, sketch.chat_id, sketch.sketch_id),
        sketchCommandSchema,
      ),
    ),
  );
  const [considering, setConsidering] = useState(() =>
    Boolean(
      readStoredCommand(
        proposalCommandKey(sketch.task_id, sketch.chat_id, null, sketch.sketch_id),
        startProposalSchema,
      ),
    ),
  );
  const [comparing, setComparing] = useState(false);
  const src = sketchFile(sketch.task_id, sketch.sketch_id, 'svg');
  return (
    <figure
      className="diagram-card sketch-card"
      aria-label={`Эскиз: ${sketch.graph.title} · вариант ${sketch.version}`}
    >
      <SketchCaption sketch={sketch} />
      <DiagramViewer
        compact
        toolsInDialog
        previewLabel={{
          title: `Прокрутка эскиза: ${sketch.graph.title} · вариант ${sketch.version}`,
          position,
        }}
        title={sketch.graph.title}
        src={src}
        puml={sketch.puml}
        svgHref={src}
        pumlHref={sketchFile(sketch.task_id, sketch.sketch_id, 'puml')}
      />
      <p className="sketch-hint">
        {sketch.kind === 'data_flow'
          ? 'Стрелки показывают движение данных от источника к получателю.'
          : 'Стрелки вызовов идут от инициатора к вызываемой системе.'}
      </p>
      <div className="sketch-type-actions">
        {sketch.parent_sketch_id && (
          <Button
            variant="outline"
            aria-expanded={comparing}
            onClick={() => setComparing(!comparing)}
          >
            Сравнить с исходным эскизом
          </Button>
        )}
        {!readOnly && (
          <>
            <Button variant="outline" aria-expanded={editing} onClick={() => setEditing(!editing)}>
              Изменить эскиз
            </Button>
            <Button
              variant="outline"
              aria-expanded={considering}
              onClick={() => setConsidering(!considering)}
            >
              Учесть эскиз в предложении
            </Button>
          </>
        )}
      </div>
      {comparing && sketch.parent_sketch_id && (
        <ParentComparison sketch={sketch} parentId={sketch.parent_sketch_id} />
      )}
      {editing && !readOnly && (
        <SketchForm
          taskId={sketch.task_id}
          chatId={sketch.chat_id}
          kind={sketch.kind}
          parent={sketch}
        />
      )}
      {considering && !readOnly && (
        <section aria-label="Предложение по выбранному эскизу">
          <p>
            Выбран эскиз «{sketch.graph.title}», вариант {sketch.version}. Проверьте основание и
            запрос перед подготовкой предложения.
          </p>
          <ProposalForm taskId={sketch.task_id} chatId={sketch.chat_id} sourceSketch={sketch} />
        </section>
      )}
      <details>
        <summary>Описание и основания</summary>
        <h4>Запрос к эскизу</h4>
        <p className="proposal-text">{sketch.instruction}</p>
        <SketchManifest sketch={sketch} />
        <SketchTechnical sketch={sketch} />
      </details>
    </figure>
  );
}

function SketchCaption({ sketch }: { sketch: SketchView }) {
  return (
    <figcaption>
      <h3>{sketch.graph.title}</h3>
      <p className="diagram-revision">
        Эскиз обсуждения · вариант {sketch.version} · {sketchKinds[sketch.kind]} ·{' '}
        <time dateTime={sketch.created_at}>
          {new Date(sketch.created_at).toLocaleString('ru-RU')}
        </time>
      </p>
      <p className="sketch-hint">
        {sketch.source.kind === 'draft'
          ? `Основание: черновик №${sketch.source.version}`
          : 'Основание: Git-редакция'}
      </p>
    </figcaption>
  );
}

function SketchTechnical({ sketch }: { sketch: SketchView }) {
  return (
    <DiagramDiagnostics className="proposal-technical">
      <p>Эскиз: {sketch.sketch_id}</p>
      <p>Сообщение: {sketch.message_id}</p>
      {sketch.parent_sketch_id && <p>Исходный эскиз: {sketch.parent_sketch_id}</p>}
      <p>
        {sketch.source.kind === 'draft'
          ? `Черновик №${sketch.source.version} · SHA-256 снимка: ${sketch.source.digest}`
          : `Git SHA: ${sketch.source.sha}`}
      </p>
      <p>SHA-256 модели: {sketch.model_digest}</p>
      <p>SHA-256 SVG: {sketch.svg_digest}</p>
      <pre>
        {JSON.stringify(
          sketch.graph.sources.map(({ ref, pin, subject }) => ({ ref, pin, subject })),
          null,
          2,
        )}
      </pre>
    </DiagramDiagnostics>
  );
}

function ParentComparison({ sketch, parentId }: { sketch: SketchView; parentId: string }) {
  const parent = useSavedSketch(sketch.task_id, parentId);
  if (parent.isPending) return <p role="status">Открываем исходный вариант…</p>;
  if (parent.isError)
    return (
      <div role="alert">
        <p>{sketchError(parent.error)}</p>
        <Button
          variant="ghost"
          onClick={() => {
            void parent.refetch();
          }}
        >
          Повторить загрузку исходного эскиза
        </Button>
      </div>
    );
  return (
    <div className="sketch-parent-comparison">
      <h4>
        Вариант {parent.data.version} → вариант {sketch.version}
      </h4>
      <p className="proposal-text">Запрос правки: {sketch.instruction}</p>
      <DiagramComparison
        before={{
          src: sketchFile(sketch.task_id, parentId, 'svg'),
          label: `Вариант ${parent.data.version} · до`,
        }}
        after={{
          src: sketchFile(sketch.task_id, sketch.sketch_id, 'svg'),
          label: `Вариант ${sketch.version} · после`,
        }}
      />
      <details>
        <summary>Описание исходного эскиза</summary>
        <SketchManifest sketch={parent.data} />
      </details>
    </div>
  );
}

function SketchManifest({ sketch }: { sketch: SketchView }) {
  const [search, setSearch] = useState('');
  const matches = (text: string) => text.toLocaleLowerCase().includes(search.toLocaleLowerCase());
  const graph = sketch.graph;
  return (
    <details className="diagram-manifest sketch-manifest">
      <summary>
        Объекты, связи и основания ({graph.nodes.length} / {graph.edges.length})
      </summary>
      <label>
        Найти в эскизе
        <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} />
      </label>
      <ul>
        {graph.nodes
          .filter((node) => matches(`${node.label} ${node.description}`))
          .map((node) => (
            <li key={node.id}>
              <strong>{node.label}</strong>
              <p>{node.description}</p>
              <Evidence evidence={node.evidence} />
            </li>
          ))}
      </ul>
      <ul>
        {graph.edges
          .filter((edge) => matches(`${edge.label} ${edge.data} ${edge.protocol} ${edge.purpose}`))
          .map((edge) => (
            <li key={edge.id}>
              <strong>{edge.label}</strong>
              <p>
                {graph.nodes.find((node) => node.id === edge.source)?.label} →{' '}
                {graph.nodes.find((node) => node.id === edge.target)?.label}
              </p>
              <p>
                {edge.kind === 'call'
                  ? 'Вызов: инициатор → получатель'
                  : 'Движение данных: источник → получатель'}
              </p>
              <dl>
                {Object.entries({
                  Данные: edge.data,
                  Назначение: edge.purpose,
                  Периодичность: edge.frequency,
                  Протокол: edge.protocol,
                  Защита: edge.security,
                  Условие: edge.condition,
                })
                  .filter(([, value]) => value)
                  .map(([label, value]) => (
                    <div key={label}>
                      <dt>{label}</dt>
                      <dd>{value}</dd>
                    </div>
                  ))}
              </dl>
              <Evidence evidence={edge.evidence} />
            </li>
          ))}
      </ul>
      {graph.notes.length > 0 && (
        <>
          <h4>Условия и ограничения</h4>
          <ul>
            {graph.notes.map((note, index) => (
              <li key={index}>{note}</li>
            ))}
          </ul>
        </>
      )}
      <details>
        <summary>Сохранённые источники</summary>
        {graph.sources.map((source) => (
          <details key={source.ref}>
            <summary>Источник {source.ref}</summary>
            <p className="proposal-text">{source.text}</p>
          </details>
        ))}
      </details>
    </details>
  );
}

function Evidence({ evidence }: { evidence: SketchView['graph']['nodes'][number]['evidence'] }) {
  return (
    <details>
      <summary>Основания</summary>
      {evidence.map((item, index) => (
        <blockquote key={index}>
          {item.ref}: {item.quote}
        </blockquote>
      ))}
    </details>
  );
}
