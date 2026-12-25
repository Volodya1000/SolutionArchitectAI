import { RotateCcw, ZoomIn, ZoomOut } from 'lucide-react';
import { Button } from '../button';
import type { useDiagramZoom } from './use-diagram-zoom';

type Props = Pick<ReturnType<typeof useDiagramZoom>, 'zoom' | 'mode' | 'setMode' | 'adjust'> & {
  fitWidth: boolean;
};
export function DiagramZoomControls({ zoom, mode, setMode, adjust, fitWidth }: Props) {
  return (
    <>
      <Button
        variant="outline"
        aria-label="Уменьшить масштаб"
        disabled={zoom <= 50}
        onClick={() => adjust(-25)}
      >
        <ZoomOut size={18} aria-hidden="true" />
      </Button>
      <output aria-live="polite" aria-label="Текущий масштаб">
        {Math.round(zoom)}%
      </output>
      <Button
        variant="outline"
        aria-label="Увеличить масштаб"
        disabled={zoom >= 300}
        onClick={() => adjust(25)}
      >
        <ZoomIn size={18} aria-hidden="true" />
      </Button>
      <Button variant="outline" onClick={() => setMode(100)}>
        <RotateCcw size={16} aria-hidden="true" /> {fitWidth ? '100%' : 'Сбросить масштаб'}
      </Button>
      {fitWidth ? (
        <label>
          Масштаб
          <select
            aria-label="Масштаб схемы"
            value={String(mode)}
            onChange={(event) => {
              const value = event.currentTarget.value;
              setMode(
                value === 'fit' || value === 'width' || value === 'readable'
                  ? value
                  : Number(value),
              );
            }}
          >
            <option value="readable">Для чтения</option>
            <option value="width">По ширине</option>
            <option value="fit">Вся схема</option>
            {[
              ...new Set([
                50,
                75,
                100,
                125,
                150,
                200,
                250,
                300,
                ...(typeof mode === 'number' ? [mode] : []),
              ]),
            ]
              .sort((a, b) => a - b)
              .map((value) => (
                <option key={value} value={value}>
                  {value}%
                </option>
              ))}
          </select>
        </label>
      ) : (
        <label>
          Масштаб
          <input
            aria-label="Масштаб схемы"
            type="range"
            min="50"
            max="300"
            step="25"
            value={zoom}
            onChange={(event) => setMode(Number(event.target.value))}
          />
        </label>
      )}
    </>
  );
}
