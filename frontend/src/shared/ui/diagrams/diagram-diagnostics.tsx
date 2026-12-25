import { useRef, useState, type ReactNode } from 'react';
import { Button } from '../button';

export function DiagramDiagnostics({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  const values = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState('');
  const copy = async () => {
    if (!values.current) return;
    try {
      await navigator.clipboard.writeText(values.current.innerText ?? values.current.textContent);
      setStatus('Скопировано');
    } catch {
      setStatus('Копирование недоступно. Выделите нужные значения ниже.');
    }
  };
  return (
    <details className={className}>
      <summary>Диагностика для разработчика</summary>
      <Button
        variant="outline"
        onClick={() => {
          void copy();
        }}
      >
        Скопировать диагностику
      </Button>
      <span role="status">{status}</span>
      <div ref={values}>{children}</div>
    </details>
  );
}
