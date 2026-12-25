import { useEffect, useRef, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Workflow, X } from 'lucide-react';
import {
  previewDocument,
  type DocumentSketch,
  type SketchKind,
} from '../../../shared/api/resources/sketches';
import { parserWarningText, type DocumentVersion } from '../../../shared/api/resources/documents';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { DiagramViewer } from '../../../shared/ui/diagrams/diagram-viewer';
import { Button } from '../../../shared/ui/button';
import { TaskLink } from '../../../shared/ui/navigation/task-link';
import { ApiError } from '../../../shared/api/errors/api-error';
import './quick-sketch.css';

const kinds = { intersystem: 'Системы и вызовы', data_flow: 'Данные и потоки' } as const;

function failureReason(error: Error) {
  if (error instanceof ApiError) {
    if (error.status === 413)
      return 'Документ превышает доступный объём контекста. Выберите более короткий документ.';
    if (error.code === 'sketch_timeout' || error.code === 'sketch_deadline_exceeded')
      return 'Модель не ответила вовремя. Повторите построение эскиза.';
    if (error.code === 'sketch_rate_limited')
      return 'Провайдер ограничил частоту запросов. Повторите позже.';
    if (error.code === 'sketch_evidence_invalid')
      return 'Связи или цитаты в эскизе не прошли проверку. Повторите построение или уточните участников и связи в BRD.';
  }
  return 'Не удалось построить эскиз. Проверьте подключение к модели и повторите запрос.';
}

export function QuickSketch({ version }: { version: DocumentVersion }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const abort = useRef<AbortController | null>(null);
  const { taskId } = useTaskScope();
  const [kind, select] = useState<SketchKind>('intersystem');
  const [results, setResults] = useState<Partial<Record<SketchKind, DocumentSketch>>>({});
  const mutation = useMutation({
    mutationFn: async (requestKind: SketchKind) => {
      const current = new AbortController();
      abort.current = current;
      return previewDocument(taskId, version.version_id, requestKind, current.signal);
    },
    retry: false,
    onSuccess: (result, requestKind) =>
      setResults((previous) => ({ ...previous, [requestKind]: result })),
  });
  useEffect(() => () => abort.current?.abort(), []);
  const result = results[kind];
  const close = () => {
    abort.current?.abort();
    mutation.reset();
  };
  return (
    <>
      <Button variant="outline" onClick={() => dialog.current?.showModal()}>
        <Workflow aria-hidden="true" size={17} />
        Быстрый эскиз по BRD
      </Button>
      <dialog
        ref={dialog}
        className="quick-sketch"
        aria-label="Предварительная архитектура"
        onClose={close}
      >
        <header>
          <h2>Предварительная архитектура</h2>
          <Button variant="outline" onClick={() => dialog.current?.close()}>
            <X aria-hidden="true" size={18} /> Закрыть
          </Button>
        </header>
        <p>
          <strong>{version.original_name}</strong> ·{' '}
          {new Date(version.uploaded_at).toLocaleString('ru-RU')}
        </p>
        <p>
          Можно начать с неполного BRD. ИИ получит только эту версию. Эскиз временный, не меняет
          черновик и не закрывает вопросы.
        </p>
        <div className="quick-options" role="group" aria-label="Вид эскиза">
          {(['intersystem', 'data_flow'] as const).map((value) => (
            <Button
              key={value}
              variant="outline"
              disabled={mutation.isPending}
              aria-pressed={kind === value}
              onClick={() => {
                mutation.reset();
                select(value);
              }}
            >
              {kinds[value]}
            </Button>
          ))}
        </div>
        {!result && !mutation.isPending && (
          <Button onClick={() => mutation.mutate(kind)}>Построить эскиз с ИИ</Button>
        )}
        {mutation.isPending && (
          <p role="status">
            <span className="quick-spinner" aria-hidden="true" /> ИИ строит эскиз и сверяет цитаты…
          </p>
        )}
        {mutation.isError && <p role="alert">{failureReason(mutation.error)}</p>}
        {result && <SketchResult result={result} />}
      </dialog>
    </>
  );
}

function SketchResult({ result }: { result: DocumentSketch }) {
  const { graph } = result;
  const svg = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(result.svg);
  return (
    <section className="sketch-result" aria-label={graph.title}>
      <h3>{graph.title}</h3>
      <p>Это гипотеза ИИ. Перед проектированием проверьте связи по документу.</p>
      {result.warnings.map((text) => (
        <p key={text} role="alert">
          {parserWarningText(text)}
        </p>
      ))}
      <DiagramViewer
        title={graph.title}
        src={svg}
        svgHref={svg}
        puml={result.puml}
        pumlHref={'data:text/plain;charset=utf-8,' + encodeURIComponent(result.puml)}
      />
      {graph.notes.length > 0 && (
        <>
          <h4>Что учесть</h4>
          <ul>
            {graph.notes.map((note, index) => (
              <li key={index}>{note}</li>
            ))}
          </ul>
        </>
      )}
      <details>
        <summary>Связи и подтверждающие цитаты</summary>
        {graph.edges.map((edge) => (
          <div key={edge.id}>
            <h4>
              {graph.nodes.find((n) => n.id === edge.source)?.label} →{' '}
              {graph.nodes.find((n) => n.id === edge.target)?.label} · {edge.label}
            </h4>
            {[...new Set(edge.evidence.map((e) => e.quote))].map((quote) => (
              <blockquote key={quote}>{quote}</blockquote>
            ))}
          </div>
        ))}
        <TaskLink to={'/documents?version=' + result.version_id}>Открыть BRD</TaskLink>
      </details>
    </section>
  );
}
