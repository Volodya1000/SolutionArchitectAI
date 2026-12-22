import { DiagramSurface } from './diagram-surface';
import { useRef, useState, type ReactNode } from 'react';
import { Maximize2, X } from 'lucide-react';
import { Button } from '../button';
import { WorkspaceDiagramViewer } from './workspace-diagram-viewer';
import { DiagramDownloads, DiagramSource } from './diagram-source';

type DiagramViewerProps = {
  help?: ReactNode;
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
  if (props.help) return <WorkspaceDiagramViewer {...props} help={props.help} />;
  return (
    <>
      <div className="diagram-actions">
        <Button variant="outline" onClick={() => dialog.current?.showModal()}>
          <Maximize2 size={16} aria-hidden="true" />{' '}
          {props.toolsInDialog ? 'Рассмотреть схему' : 'Развернуть схему'}
        </Button>
        {!props.toolsInDialog && (
          <DiagramDownloads pumlHref={props.pumlHref} svgHref={props.svgHref} />
        )}
      </div>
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
        <header className="diagram-dialog-heading">
          <h3>{props.title}</h3>
          <Button ref={closeButton} variant="outline" onClick={() => dialog.current?.close()}>
            <X size={18} aria-hidden="true" />
            Закрыть схему
          </Button>
        </header>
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
