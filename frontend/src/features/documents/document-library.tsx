import { Archive, ChevronDown, ChevronRight } from 'lucide-react';
import { useEffect, useRef, useState, type RefObject } from 'react';
import type { Document } from '../../shared/api/resources/documents';
import { Button } from '../../shared/ui/button';
import { ArchiveDialog, type ArchiveTarget } from './archive-dialog';
import { DocumentCard } from './document-card';
import { UploadForm } from './upload/upload-form';
import type { DocumentSelection } from './use-document-selection';

type Library = {
  documents: Document[] | undefined;
  compareId: string | null;
  selection: DocumentSelection;
};

export function DocumentLibrary({ documents, compareId, selection }: Library) {
  const [destination, setDestination] = useState('');
  const [request, setRequest] = useState<ArchiveTarget | null>(null);
  const [notice, setNotice] = useState('');
  const selector = useRef<HTMLSelectElement>(null);
  const archive = useRef<HTMLButtonElement>(null);
  const focusAfterMove = useRef<ArchiveTarget | null>(null);
  const all = documents ?? [];
  const active = all.filter((document) => !document.archived_at);
  const archived = all.filter((document) => document.archived_at);
  const [open, setOpen] = useState<boolean | null>(null);
  const expanded = open ?? archived.some((document) => document.file_id === compareId);

  useEffect(() => {
    const target = focusAfterMove.current;
    if (request || !target) return;
    const moved = documents?.find((item) => item.file_id === target.fileId);
    if (!moved || Boolean(moved.archived_at) !== target.archived) return;
    const control = target.archived
      ? archive.current
      : document.getElementById('document-' + target.fileId);
    control?.focus();
    focusAfterMove.current = null;
  }, [documents, request]);

  function addVersion(fileId: string) {
    setDestination(fileId);
    selector.current?.focus();
    selector.current?.scrollIntoView?.({ block: 'center' });
  }
  function done(target: ArchiveTarget) {
    setRequest(null);
    setNotice(target.label + (target.archived ? ' — в архиве.' : ' — снова доступно.'));
    if (target.versionId) return;
    if (target.fileId === destination) setDestination('');
    focusAfterMove.current = target;
  }
  function card(document: Document) {
    const compare = document.file_id === compareId;
    return (
      <DocumentCard
        key={document.file_id + String(compare)}
        compare={compare}
        document={document}
        selection={selection}
        addVersion={addVersion}
        request={setRequest}
      />
    );
  }
  return (
    <>
      <UploadDestination
        documents={active}
        selector={selector}
        destination={destination}
        setDestination={setDestination}
      />
      {documents?.length === 0 && (
        <p className="notice">Документов пока нет. Загрузите исходный BRD для анализа.</p>
      )}
      <p role="status" className="notice archive-status">
        {notice}
      </p>
      {archived.length > 0 && (
        <section className="document-archive" aria-label="Архив документов">
          <Button
            ref={archive}
            variant="outline"
            aria-expanded={expanded}
            onClick={() => setOpen(!expanded)}
          >
            <Archive aria-hidden="true" size={16} />
            Архив документов ({archived.length})
            {expanded ? (
              <ChevronDown aria-hidden="true" size={16} />
            ) : (
              <ChevronRight aria-hidden="true" size={16} />
            )}
          </Button>
          {expanded && (
            <>
              <p className="notice">
                Документы доступны для просмотра. Восстановите документ, чтобы выбрать его для
                анализа или добавить версию.
              </p>
              <div className="document-list">{archived.map(card)}</div>
            </>
          )}
        </section>
      )}
      <div className="document-list">{active.map(card)}</div>
      {request && <ArchiveDialog target={request} cancel={() => setRequest(null)} done={done} />}
    </>
  );
}

function UploadDestination({
  documents,
  destination,
  setDestination,
  selector,
}: {
  documents: Document[];
  destination: string;
  setDestination: (id: string) => void;
  selector: RefObject<HTMLSelectElement | null>;
}) {
  const target = documents.find((document) => document.file_id === destination);
  return (
    <section className="surface-card document-card" aria-label="Загрузка документа">
      {documents.length > 0 && (
        <div className="upload-destination">
          <label htmlFor="upload-destination">Куда загрузить файл</label>
          <select
            ref={selector}
            id="upload-destination"
            aria-describedby="destination-help"
            value={target?.file_id ?? ''}
            onChange={(event) => setDestination(event.target.value)}
          >
            <option value="">Новый документ</option>
            {documents.map((document) => (
              <option key={document.file_id} value={document.file_id}>
                Новая версия · {document.name}
              </option>
            ))}
          </select>
          <small id="destination-help">
            {target
              ? 'Предыдущие версии сохранятся. Сравните их в истории документа.'
              : 'Чтобы обновить BRD, выберите его название в списке.'}
          </small>
        </div>
      )}
      {target ? (
        <UploadForm key={target.file_id} fileId={target.file_id} name={target.name} />
      ) : (
        <UploadForm key="new" />
      )}
      <p className="notice">Доступные расширения: .txt, .md, .markdown, .pdf, .docx.</p>
    </section>
  );
}
