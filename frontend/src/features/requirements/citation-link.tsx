import { X } from 'lucide-react';
import { type ReactNode, useEffect, useId, useRef, useState } from 'react';
import type { SourceRef } from '../../shared/api/resources/extractions';
import { locatorText } from '../../shared/api/resources/documents';
import { Button } from '../../shared/ui/button';
import { sameDisplayText } from '../../shared/ui/content/display-text';
import { useDocumentVersionLabel } from '../../shared/ui/labels/use-document-version-label';
import { SourceLink } from '../../shared/ui/navigation/source-return';

type CitationProps = {
  source: SourceRef;
  versionId: string;
  selection: { id: string; label: string };
  runId: string;
  children: ReactNode;
};

export function CitationLink({ source, versionId, selection, runId, children }: CitationProps) {
  const [trigger, show] = useState<HTMLAnchorElement | null>(null);
  const query = new URLSearchParams({
    version: versionId,
    fragment: source.fragment_id,
    run: runId,
  });
  const link = { to: '/documents?' + query.toString(), selection, runId };
  return (
    <>
      <SourceLink {...link} onPreview={show}>
        {children}
      </SourceLink>
      {trigger && (
        <CitationDialog
          versionId={versionId}
          source={source}
          requirementText={selection.label}
          close={() => {
            show(null);
            trigger.focus({ preventScroll: true });
          }}
        >
          <SourceLink {...link}>Открыть в документе</SourceLink>
        </CitationDialog>
      )}
    </>
  );
}

function CitationDialog({
  versionId,
  source,
  requirementText,
  close,
  children,
}: Pick<CitationProps, 'versionId' | 'source' | 'children'> & {
  requirementText: string;
  close: () => void;
}) {
  const title = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const { label } = useDocumentVersionLabel(versionId);
  useEffect(() => {
    const element = dialog.current;
    if (element?.showModal) element.showModal();
    else element?.setAttribute('open', '');
  }, []);
  return (
    <dialog className="citation-dialog" aria-labelledby={title} ref={dialog} onClose={close}>
      <header>
        <h2 id={title}>Цитата из документа</h2>
        <Button
          type="button"
          variant="outline"
          onClick={() => (dialog.current?.close ? dialog.current.close() : close())}
        >
          <X size={18} aria-hidden="true" /> Закрыть просмотр
        </Button>
      </header>
      <div className="citation-body">
        <strong>{label}</strong>
        {source.status !== 'verified' && (
          <p className="evidence-warning">Цитата не подтверждена. Сверьте её с документом.</p>
        )}
        {source.quote.trim() ? (
          <blockquote>{source.quote}</blockquote>
        ) : (
          <p>Текст цитаты недоступен.</p>
        )}
        {!sameDisplayText(source.quote, requirementText) && (
          <div>
            <strong>Формулировка модели</strong>
            <p>{requirementText}</p>
          </div>
        )}
        {source.locator && (
          <details>
            <summary>Технические сведения источника</summary>
            <p>{locatorText(source.locator)}</p>
            <p className="version-meta">
              Версия {versionId} · Фрагмент {source.fragment_id}
            </p>
          </details>
        )}
      </div>
      <footer>{children}</footer>
    </dialog>
  );
}
