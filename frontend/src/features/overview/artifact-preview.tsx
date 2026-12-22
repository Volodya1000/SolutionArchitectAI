import { useQuery } from '@tanstack/react-query';
import { X } from 'lucide-react';
import { type ReactNode, useEffect, useRef, useState } from 'react';
import type { ExportFile, ExportPinOutput } from '../../shared/api/generated/types.gen';
import { downloadExport, exportError } from '../../shared/api/resources/draft-export';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { Button } from '../../shared/ui/button';
import { TaskLink } from '../../shared/ui/navigation/task-link';

type Props = {
  diagramAction: ReactNode;
  guidance: ReactNode;
  title: string;
  files: readonly ExportFile[];
  pin: ExportPinOutput;
  close: () => void;
};

export function ArtifactPreview({ title, files, pin, close, guidance, diagramAction }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [source, setSource] = useState(false);
  const file = files[source ? 1 : 0]!;
  const { key } = useTaskScope();
  const content = useQuery({
    queryKey: [...key, 'artifact-preview', pin, file],
    queryFn: async () => (await downloadExport(pin, file)).text(),
    retry: false,
    gcTime: 0,
    refetchOnWindowFocus: false,
  });
  const viewId = content.data?.match(/\bview=([\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12})\b/)?.[1];
  useEffect(() => {
    const el = dialog.current;
    if (el?.showModal) el.showModal();
    else el?.setAttribute('open', '');
  }, []);
  return (
    <dialog
      ref={dialog}
      className="artifact-preview"
      aria-labelledby="artifact-title"
      onClose={close}
    >
      <header>
        <h2 id="artifact-title">
          {title} · Черновик №{pin.draft.version}
        </h2>
        {diagramAction}
        {files.length > 1 && (
          <>
            {viewId && (
              <TaskLink
                className="text-link"
                to={`/model?snapshot=${encodeURIComponent(JSON.stringify(pin.draft))}&view=${viewId}&section=${file.startsWith('A-03') ? 'data' : 'interactions'}&tab=diagram`}
              >
                Открыть в модели
              </TaskLink>
            )}
            <Button variant="outline" onClick={() => setSource(!source)}>
              {source ? 'Показать схему' : 'Показать PlantUML'}
            </Button>
          </>
        )}
        <Button
          variant="outline"
          onClick={() =>
            dialog.current?.open && dialog.current.close ? dialog.current.close() : close()
          }
        >
          <X className="artifact-close-icon" aria-hidden="true" size={18} /> Закрыть просмотр
        </Button>
      </header>
      {content.isPending ? (
        <p role="status">Открываем {file}…</p>
      ) : content.isError ? (
        <div role="alert">
          {exportError(content.error)}{' '}
          <Button onClick={() => void content.refetch()}>Повторить</Button>
        </div>
      ) : (
        <FileContent guidance={guidance} file={file} title={title} text={content.data} />
      )}
    </dialog>
  );
}

function FileContent({
  file,
  title,
  text,
  guidance,
}: {
  guidance: ReactNode;
  file: ExportFile;
  title: string;
  text: string;
}) {
  if (file.endsWith('.svg'))
    return <img alt={title} src={'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(text)} />;
  if (file.endsWith('.html')) {
    // Navigation inside the offline ZIP has no targets in a single-file preview.
    const doc = new DOMParser().parseFromString(text, 'text/html');
    const empty = doc.querySelector('.empty-catalog h2');
    if (empty && guidance)
      return (
        <div>
          <h3>{empty.textContent}</h3>
          {guidance}
        </div>
      );
    doc
      .querySelectorAll('main > .eyebrow, main > h1, main > nav, footer')
      .forEach((element) => element.remove());
    doc.querySelectorAll('a').forEach((link) => previewLink(doc, link, file));
    return (
      <iframe
        title={title}
        sandbox=""
        referrerPolicy="no-referrer"
        srcDoc={'<!doctype html>' + doc.documentElement.outerHTML}
      />
    );
  }
  return <pre>{text}</pre>;
}
function previewLink(doc: Document, link: HTMLAnchorElement, file: ExportFile) {
  const [path, anchor] = (link.getAttribute('href') ?? '').split('#');
  if (path === 'index.html') {
    link.remove();
  } else if ((!path || path === file) && anchor && doc.getElementById(anchor)) {
    link.setAttribute('href', 'about:srcdoc#' + anchor);
  } else {
    link.replaceWith(...link.childNodes);
  }
}
