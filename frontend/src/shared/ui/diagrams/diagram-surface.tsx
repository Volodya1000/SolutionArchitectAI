import { useRef, useState, type RefObject, type ReactNode } from 'react';
import { DiagramZoomControls } from './diagram-zoom-controls';
import { useDiagramZoom } from './use-diagram-zoom';
export function DiagramSurface({
  src,
  title,
  canvasRef,
  focusPoint,
  fitWidth = false,
  readable = false,
  leadingTools,
  trailingTools,
}: {
  src: string;
  title: string;
  canvasRef?: RefObject<HTMLDivElement | null> | undefined;
  focusPoint?: { x: number; y: number } | undefined;
  fitWidth?: boolean;
  readable?: boolean;
  leadingTools?: ReactNode;
  trailingTools?: ReactNode;
}) {
  const localCanvas = useRef<HTMLDivElement>(null);
  const canvas = canvasRef ?? localCanvas;
  const { zoom, width, setSize, mode, setMode, adjust } = useDiagramZoom(
    canvas,
    fitWidth ? (readable ? 'readable' : 'fit') : 100,
    focusPoint,
  );
  const [error, setError] = useState(false);
  return (
    <div className="diagram-surface">
      <div className="diagram-actions diagram-toolbar">
        {leadingTools}
        <DiagramZoomControls {...{ zoom, mode, setMode, adjust, fitWidth }} />
        {trailingTools}
      </div>
      {!fitWidth && (
        <p className="diagram-hint">
          Ctrl/⌘ + колесо или +/− — масштаб; 0 — сброс; стрелки — прокрутка.
        </p>
      )}
      {/* Canvas supports keyboard shortcuts in addition to native arrow scrolling. */}
      {/* eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions */}
      <div
        ref={canvas}
        className={fitWidth ? 'diagram-zoom-canvas diagram-fit' : 'diagram-zoom-canvas'}
        role="region"
        aria-label="Прокрутка увеличенной схемы"
        // Keyboard users need a focus target for scrolling and diagram shortcuts.
        // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
        tabIndex={0}
        onKeyDown={(event) => {
          if (!['+', '=', '-', '0'].includes(event.key)) return;
          event.preventDefault();
          if (event.key === '0') setMode(100);
          else adjust(event.key === '-' ? -25 : 25);
        }}
      >
        <img
          src={src}
          alt={title}
          style={{ width: width ? (width * zoom) / 100 : undefined, maxWidth: 'none' }}
          onLoad={(event) => {
            setSize({
              width: event.currentTarget.naturalWidth,
              height: event.currentTarget.naturalHeight,
            });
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
