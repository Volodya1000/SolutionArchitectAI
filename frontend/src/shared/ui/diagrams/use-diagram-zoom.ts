import { useEffect, useRef, useState, type RefObject } from 'react';

type Point = { x: number; y: number };

export function useDiagramZoom(
  canvas: RefObject<HTMLDivElement | null>,
  fitWidth: boolean,
  focusPoint?: Point,
) {
  const [manual, setManual] = useState<number | null>(fitWidth ? null : 100);
  const [{ width, height }, setSize] = useState({ width: 0, height: 0 });
  const [available, setAvailable] = useState({ width: 0, height: 0 });
  const fit =
    width && available.width
      ? Math.min(
          available.width / width,
          height && available.height ? available.height / height : Infinity,
          2,
        )
      : 1;
  const zoom = manual ?? fit * 100;
  const currentZoom = useRef(zoom);
  useEffect(() => {
    currentZoom.current = zoom;
  }, [zoom]);
  const adjust = (step: number) => setManual(clampZoom(zoom + step));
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
      setManual(clampZoom(currentZoom.current + (event.deltaY < 0 ? 25 : -25)));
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
  return { zoom, width, setSize, manual, setManual, adjust };
}

function clampZoom(value: number) {
  return Math.min(300, Math.max(50, Math.round(value)));
}
