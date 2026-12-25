import { useEffect, useRef, useState, type RefObject } from 'react';

type Point = { x: number; y: number };
export type ZoomMode = 'fit' | 'width' | 'readable' | number;

function scale(mode: ZoomMode, horizontal: number, vertical: number) {
  if (typeof mode === 'number') return mode;
  if (mode === 'width') return horizontal * 100;
  const full = Math.min(horizontal, vertical, 2);
  return (mode === 'readable' ? Math.max(1, full) : full) * 100;
}

export function useDiagramZoom(
  canvas: RefObject<HTMLDivElement | null>,
  initial: ZoomMode,
  focusPoint?: Point,
) {
  const [mode, setMode] = useState<ZoomMode>(initial);
  const [{ width, height }, setSize] = useState({ width: 0, height: 0 });
  const [available, setAvailable] = useState({ width: 0, height: 0 });
  const zoom = scale(
    mode,
    width && available.width ? available.width / width : 1,
    height && available.height ? available.height / height : Infinity,
  );
  const currentZoom = useRef(zoom);
  useEffect(() => {
    currentZoom.current = zoom;
  }, [zoom]);
  const adjust = (step: number) => setMode(clampZoom(zoom + step));
  useEffect(() => {
    const element = canvas.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => {
      if (entry) setAvailable(entry.contentRect);
    });
    observer.observe(element);
    const wheel = (event: WheelEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.deltaY === 0) return;
      event.preventDefault();
      setMode(clampZoom(currentZoom.current + (event.deltaY < 0 ? 25 : -25)));
    };
    element.addEventListener('wheel', wheel, { passive: false });
    return () => {
      observer.disconnect();
      element.removeEventListener('wheel', wheel);
    };
  }, [canvas]);
  const x = focusPoint?.x;
  const y = focusPoint?.y;
  useEffect(() => {
    const element = canvas.current;
    if (!element || !width || x === undefined || y === undefined) return;
    element.scrollTo({
      left: Math.max(0, (x * zoom) / 100 - element.clientWidth / 2),
      top: Math.max(0, (y * zoom) / 100 - element.clientHeight / 2),
    });
  }, [canvas, x, y, zoom, width]);
  return { zoom, width, setSize, mode, setMode, adjust };
}

function clampZoom(value: number) {
  return Math.min(300, Math.max(50, Math.round(value)));
}
