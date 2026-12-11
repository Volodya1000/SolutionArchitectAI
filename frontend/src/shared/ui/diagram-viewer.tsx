import { useEffect, useRef, useState, type RefObject } from 'react';
import { Maximize2, RotateCcw, ZoomIn, ZoomOut } from 'lucide-react';
import { Button } from './button';

type DiagramViewerProps = {
  title: string;
  src: string;
  puml: string;
  svgHref: string;
  pumlHref: string;
  compact?: boolean;
  focusPoint?: { x: number; y: number } | undefined;
};

export function DiagramViewer(props: DiagramViewerProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const dialogCanvas = useRef<HTMLDivElement>(null);
  const [imageError, setImageError] = useState(false);
  return (
    <>
      {props.compact ? (
        <div className="diagram-canvas">
          <img
            src={props.src}
            alt={`Схема «${props.title}». Объекты и отношения перечислены ниже.`}
            onError={() => setImageError(true)}
          />
        </div>
      ) : (
        <DiagramSurface src={props.src} title={props.title} focusPoint={props.focusPoint} />
      )}
      {imageError && (
        <p role="alert">Изображение этой редакции недоступно. Текущая модель не подставляется.</p>
      )}
      <div className="diagram-actions">
        <Button variant="outline" onClick={() => dialog.current?.showModal()}>
          <Maximize2 size={16} aria-hidden="true" /> Развернуть схему
        </Button>
        <a className="button button-outline" href={props.pumlHref} download="view.puml">
          Скачать .puml
        </a>
        <a className="button button-outline" href={props.svgHref} download="view.svg">
          Скачать SVG
        </a>
      </div>
      <DiagramSource puml={props.puml} />
      <dialog
        ref={dialog}
        className="diagram-dialog"
        aria-label={`Увеличенная схема: ${props.title}`}
        onKeyDown={(event) => {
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
      </dialog>
    </>
  );
}

function DiagramSurface({
  src,
  title,
  canvasRef,
  focusPoint,
}: {
  src: string;
  title: string;
  canvasRef?: RefObject<HTMLDivElement | null>;
  focusPoint?: { x: number; y: number } | undefined;
}) {
  const localCanvas = useRef<HTMLDivElement>(null);
  const canvas = canvasRef ?? localCanvas;
  const [zoom, setZoom] = useState(100);
  const [width, setWidth] = useState<number>();
  const [error, setError] = useState(false);
  const adjust = (step: number) => setZoom((value) => Math.min(300, Math.max(50, value + step)));
  useEffect(() => {
    const element = canvas.current;
    const wheel = (event: WheelEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.deltaY === 0) return;
      event.preventDefault();
      setZoom((value) => Math.min(300, Math.max(50, value + (event.deltaY < 0 ? 25 : -25))));
    };
    element?.addEventListener('wheel', wheel, { passive: false });
    return () => element?.removeEventListener('wheel', wheel);
  }, [canvas]);
  return (
    <div className="diagram-surface">
      <div className="diagram-actions">
        <Button
          variant="outline"
          aria-label="Уменьшить масштаб"
          disabled={zoom <= 50}
          onClick={() => adjust(-25)}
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
          onClick={() => adjust(25)}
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
      <p className="diagram-hint">
        Ctrl/⌘ + колесо или +/− — масштаб; 0 — сброс; стрелки — прокрутка.
      </p>
      {/* Canvas supports keyboard shortcuts in addition to native arrow scrolling. */}
      {/* eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions */}
      <div
        ref={canvas}
        className="diagram-zoom-canvas"
        role="region"
        aria-label="Прокрутка увеличенной схемы"
        // Keyboard users need a focus target for scrolling and diagram shortcuts.
        // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
        tabIndex={0}
        onKeyDown={(event) => {
          if (!['+', '=', '-', '0'].includes(event.key)) return;
          event.preventDefault();
          if (event.key === '0') setZoom(100);
          else adjust(event.key === '-' ? -25 : 25);
        }}
      >
        <img
          src={src}
          alt={title}
          style={{ width: width ? (width * zoom) / 100 : undefined, maxWidth: 'none' }}
          onLoad={(event) => {
            setWidth(event.currentTarget.naturalWidth);
            if (focusPoint && canvas.current) {
              canvas.current.scrollLeft = Math.max(
                0,
                focusPoint.x - canvas.current.clientWidth / 2,
              );
              canvas.current.scrollTop = Math.max(
                0,
                focusPoint.y - canvas.current.clientHeight / 2,
              );
            }
          }}
          onError={() => setError(true)}
        />
      </div>
      {error && (
        <p role="alert">
          Изображение этой редакции недоступно. Скачайте исходник или повторите чтение.
        </p>
      )}
    </div>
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
