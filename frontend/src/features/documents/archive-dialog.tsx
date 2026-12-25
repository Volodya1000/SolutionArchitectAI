import { useQueryClient } from '@tanstack/react-query';
import { Archive, ArchiveRestore } from 'lucide-react';
import { useEffect, useRef } from 'react';
import { documentListOptions, useDocumentArchive } from '../../shared/api/queries/document-queries';
import type {
  ArchiveSelection,
  Document,
  DocumentVersion,
} from '../../shared/api/resources/documents';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { Button } from '../../shared/ui/button';
import { documentVersionLabel } from '../../shared/ui/labels/resource-labels';

export type ArchiveTarget = ArchiveSelection & { label: string; name: string };
export type RequestArchive = (target: ArchiveTarget) => void;

export function ArchiveButton({
  document,
  request,
  version,
  versions,
}: {
  document: Document;
  request: RequestArchive;
  version?: DocumentVersion;
  versions?: DocumentVersion[];
}) {
  const archived = version
    ? document.archived_version_ids.includes(version.version_id)
    : Boolean(document.archived_at);
  const label = version ? documentVersionLabel(version, versions) : document.name;
  const target = {
    fileId: document.file_id,
    versionId: version?.version_id ?? null,
    archived: !archived,
    label,
    name: document.name,
  };
  const action = archived ? 'Восстановить' : 'Архивировать';
  const Icon = archived ? ArchiveRestore : Archive;
  return (
    <Button
      variant="ghost"
      aria-haspopup="dialog"
      aria-label={action + (version ? ' ' : ' документ ') + label}
      onClick={() => request(target)}
    >
      <Icon size={16} aria-hidden="true" />
      {action}
      {!version && ' документ'}
    </Button>
  );
}

function confirmation(target: ArchiveTarget) {
  if (target.versionId)
    return target.archived
      ? [
          'Архивировать версию?',
          'Эта версия исчезнет из выбора для нового анализа. Остальные версии останутся без изменений. Версию можно восстановить из истории.',
        ]
      : [
          'Восстановить версию?',
          'Эту версию снова можно будет выбрать для анализа. Остальные версии сохранят своё состояние.',
        ];
  return target.archived
    ? [
        'Архивировать документ целиком?',
        'Все версии исчезнут из выбора для нового анализа. Добавить версию можно будет после восстановления документа из архива.',
      ]
    : [
        'Восстановить документ?',
        'Документ снова появится в основном списке. Версии, отправленные в архив отдельно, останутся в архиве.',
      ];
}

export function ArchiveDialog({
  target,
  cancel,
  done,
}: {
  target: ArchiveTarget;
  cancel: () => void;
  done: RequestArchive;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const scope = useTaskScope();
  const client = useQueryClient();
  const mutation = useDocumentArchive();
  const [title, body] = confirmation(target);
  useEffect(() => {
    const node = dialog.current;
    if (!node || node.open) return;
    if (node.showModal) node.showModal();
    else node.setAttribute('open', '');
  }, []);
  function dismiss() {
    dialog.current?.close?.();
    cancel();
  }
  function finish() {
    dialog.current?.close?.();
    done(target);
  }
  function submit() {
    mutation.mutate(target, {
      onSuccess: finish,
      onError: () => {
        // A response can be lost after the write. The mutation refreshes the
        // list before this callback, so trust the observed state in that case.
        const document = client
          .getQueryData(documentListOptions(scope).queryKey)
          ?.find((item) => item.file_id === target.fileId);
        if (!document) return;
        const archived = target.versionId
          ? document.archived_version_ids.includes(target.versionId)
          : Boolean(document.archived_at);
        if (archived === target.archived) finish();
      },
    });
  }
  return (
    <dialog
      ref={dialog}
      className="archive-dialog"
      aria-labelledby="archive-title"
      aria-describedby="archive-description"
      onCancel={(event) => {
        event.preventDefault();
        if (!mutation.isPending) dismiss();
      }}
    >
      <h2 id="archive-title">{title}</h2>
      <div id="archive-description">
        <strong>{target.label}</strong>
        {target.versionId && <p>Документ «{target.name}»</p>}
        <p>{body}</p>
        <p>Файлы, цитаты и история изменений сохранятся.</p>
      </div>
      {mutation.isError && (
        <p className="error-text" role="alert">
          {mutation.error.message}
        </p>
      )}
      <footer>
        <Button variant="outline" disabled={mutation.isPending} onClick={dismiss}>
          Отмена
        </Button>
        <Button disabled={mutation.isPending} onClick={submit}>
          {mutation.isPending ? 'Сохраняем…' : target.archived ? 'В архив' : 'Восстановить'}
        </Button>
      </footer>
    </dialog>
  );
}
