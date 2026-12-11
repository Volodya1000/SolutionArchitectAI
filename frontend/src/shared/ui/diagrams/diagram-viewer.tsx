import { DiagramSurface } from './diagram-surface';
import { useRef, useState } from 'react';
import { Maximize2 } from 'lucide-react';
import { Button } from '../button';

type DiagramViewerProps = {
  title: string;
  src: string;
  puml: string;
  svgHref: string;
  pumlHref: string;
  compact?: boolean;
  focusPoint?: { x: number; y: number } | undefined;
  toolsInDialog?: boolean;
  readablePreview?: boolean;
};

export function DiagramViewer(props: DiagramViewerProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const dialogCanvas = useRef<HTMLDivElement>(null);
  const [imageError, setImageError] = useState(false);
  return (
    <>
      {props.compact ? (
        <CompactDiagram
          src={props.src}
          title={props.title}
          readable={props.readablePreview ?? false}
          onError={() => setImageError(true)}
        />
      ) : (
        <DiagramSurface src={props.src} title={props.title} focusPoint={props.focusPoint} />
      )}
      {imageError && (
        <p role="alert">Изображение этой редакции недоступно. Текущая модель не подставляется.</p>
      )}
      <div className="diagram-actions">
        <Button variant="outline" onClick={() => dialog.current?.showModal()}>
          <Maximize2 size={16} aria-hidden="true" />{' '}
          {props.toolsInDialog ? 'Рассмотреть схему' : 'Развернуть схему'}
        </Button>
        {!props.toolsInDialog && (
          <DiagramDownloads pumlHref={props.pumlHref} svgHref={props.svgHref} />
        )}
      </div>
      {!props.toolsInDialog && <DiagramSource puml={props.puml} />}
      <dialog
        ref={dialog}
        className="diagram-dialog"
        aria-label={`Увеличенная схема: ${props.title}`}
        onKeyDown={(event) => {
          if (props.toolsInDialog) return;
          if (event.key !== 'Tab') return;
          if (event.shiftKey && event.target === closeButton.current) {
            event.preventDefault();
            dialogCanvas.current?.focus();
          }
          if (!event.shiftKey && event.target === dialogCanvas.current) {
            event.preventDefault();
            closeButton.current?.focus();
          }
        }}
      >
        <Button ref={closeButton} variant="outline" onClick={() => dialog.current?.close()}>
          Закрыть схему
        </Button>
        <h3>{props.title}</h3>
        <DiagramSurface
          src={props.src}
          title={props.title}
          canvasRef={dialogCanvas}
          focusPoint={props.focusPoint}
        />
        {props.toolsInDialog && (
          <>
            <div className="diagram-actions">
              <DiagramDownloads pumlHref={props.pumlHref} svgHref={props.svgHref} />
            </div>
            <DiagramSource puml={props.puml} />
          </>
        )}
      </dialog>
    </>
  );
}

function CompactDiagram({
  src,
  title,
  readable,
  onError,
}: {
  src: string;
  title: string;
  readable: boolean;
  onError: () => void;
}) {
  const [width, setWidth] = useState<number>();
  return (
    <>
      <div
        className={`diagram-canvas${readable ? ' diagram-readable-preview' : ''}`}
        role={readable ? 'region' : undefined}
        aria-label={readable ? `Прокрутка эскиза: ${title}` : undefined}
        // Wide sketch previews preserve readable labels and need keyboard scrolling.
        tabIndex={readable ? 0 : undefined}
      >
        <img
          src={src}
          alt={`Схема «${title}». Объекты и отношения перечислены ниже.`}
          style={{ width: readable && width ? width * 1.25 : undefined }}
          onLoad={(event) => setWidth(event.currentTarget.naturalWidth)}
          onError={onError}
        />
      </div>
      {readable && (
        <p className="diagram-hint">
          Прокрутите схему свайпом или стрелками. Кнопка «Рассмотреть схему» откроет большой
          просмотр.
        </p>
      )}
    </>
  );
}

function DiagramDownloads({ pumlHref, svgHref }: { pumlHref: string; svgHref: string }) {
  return (
    <>
      <a className="button button-outline" href={pumlHref} download="view.puml">
        Скачать .puml
      </a>
      <a className="button button-outline" href={svgHref} download="view.svg">
        Скачать SVG
      </a>
    </>
  );
}

function DiagramSource({ puml }: { puml: string }) {
  const [copy, setCopy] = useState('');
  const copySource = async () => {
    try {
      await navigator.clipboard.writeText(puml);
      setCopy('Исходник скопирован');
    } catch {
      setCopy('Копирование недоступно. Выделите исходник или скачайте .puml.');
    }
  };
  return (
    <details className="diagram-source">
      <summary>Исходник PlantUML</summary>
      <Button
        variant="outline"
        onClick={() => {
          void copySource();
        }}
      >
        Копировать PlantUML
      </Button>
      <span role="status">{copy}</span>
      {/* Source is keyboard focusable so its overflow can be scrolled. */}
      {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex */}
      <pre role="region" tabIndex={0} aria-label="Исходник PlantUML">
        <code>{puml}</code>
      </pre>
    </details>
  );
}
