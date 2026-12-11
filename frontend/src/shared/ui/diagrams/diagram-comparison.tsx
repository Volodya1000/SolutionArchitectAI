import { useState } from 'react';
import { Button } from '../button';

type ComparedImage = { src: string; label: string };

export function DiagramComparison({
  before,
  after,
}: {
  before: ComparedImage;
  after: ComparedImage;
}) {
  const [mode, setMode] = useState<'pair' | 'overlay'>('pair');
  const [cut, setCut] = useState(50);
  const [zoom, setZoom] = useState(100);
  const [failed, setFailed] = useState(false);
  const picture = (entry: ComparedImage) => (
    <img src={entry.src} alt={entry.label} draggable={false} onError={() => setFailed(true)} />
  );
  return (
    <section className="diagram-comparison" aria-label="Сравнение эскизов">
      <div className="diagram-actions">
        <div role="group" aria-label="Способ сравнения">
          <Button variant="outline" aria-pressed={mode === 'pair'} onClick={() => setMode('pair')}>
            Рядом
          </Button>
          <Button
            variant="outline"
            aria-pressed={mode === 'overlay'}
            onClick={() => setMode('overlay')}
          >
            Наложение
          </Button>
        </div>
        <label>
          Масштаб сравнения{' '}
          <select value={zoom} onChange={(event) => setZoom(Number(event.target.value))}>
            <option value={100}>Вписать</option>
            <option value={150}>150%</option>
            <option value={200}>200%</option>
            <option value={300}>300%</option>
          </select>
        </label>
      </div>
      <div className="comparison-legend">
        <span>{before.label}</span>
        <span>{after.label}</span>
      </div>
      {/* A named focus target enables keyboard scrolling of enlarged images. */}
      <div
        className="comparison-scroll"
        role="region"
        // Named scroll regions need a keyboard focus target.
        // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
        tabIndex={0}
        aria-label="Сравниваемые изображения"
      >
        <div className="comparison-sheet" style={{ width: `${zoom}%` }}>
          {mode === 'pair' ? (
            <div className="comparison-pair">
              <div>{picture(before)}</div>
              <div>{picture(after)}</div>
            </div>
          ) : (
            <div className="comparison-overlay">
              {picture(after)}
              <div className="comparison-before" style={{ clipPath: `inset(0 ${100 - cut}% 0 0)` }}>
                {picture(before)}
              </div>
              <span className="comparison-divider" style={{ left: `${cut}%` }} aria-hidden="true" />
            </div>
          )}
        </div>
      </div>
      {mode === 'overlay' && (
        <label className="comparison-range">
          Граница между изображениями
          <input
            type="range"
            aria-label="Граница между изображениями"
            min={0}
            max={100}
            value={cut}
            aria-valuetext={`До ${cut}%, после ${100 - cut}%`}
            onChange={(event) => setCut(Number(event.target.value))}
          />
          <span>
            Слева — исходный эскиз, справа — исправленный. Используйте ползунок или клавиши со
            стрелками.
          </span>
        </label>
      )}
      {failed && (
        <p role="alert">
          Одно из изображений недоступно. Сравните сохранённые описания объектов и связей.
        </p>
      )}
    </section>
  );
}
