import { useState } from 'react';
import { Button } from '../button';

export function DiagramDownloads({ pumlHref, svgHref }: { pumlHref: string; svgHref: string }) {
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

export function DiagramSource({ puml, open }: { puml: string; open?: boolean }) {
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
    <details className="diagram-source" open={open}>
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
