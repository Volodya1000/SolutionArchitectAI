import { useEffect, useMemo, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ArrowRight, GitCompare, X } from 'lucide-react';
import { parsedDocumentOptions } from '../../../shared/api/queries/document-queries';
import type { DocumentVersion } from '../../../shared/api/resources/documents';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { Button } from '../../../shared/ui/button';
import { documentVersionLabel } from '../../../shared/ui/labels/resource-labels';
import { TaskLink } from '../../../shared/ui/navigation/task-link';
import { changedPassages } from './text-diff';
import { Words, type TextChange } from '../../../shared/ui/content/word-diff';
import '../../../shared/ui/content/comparison.css';

type Props = { versions: DocumentVersion[]; archivedIds: string[]; choose: (id: string) => void };

export function VersionComparison({
  versions,
  archivedIds,
  choose,
  initialOpen,
}: Props & { initialOpen: boolean }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(initialOpen);
  useEffect(() => {
    const node = dialog.current;
    if (open && node && !node.open) {
      if (node.showModal) node.showModal();
      else node.setAttribute('open', '');
    }
  }, [open]);
  if (versions.length < 2) return null;
  return (
    <>
      <Button variant="outline" onClick={() => setOpen(true)}>
        <GitCompare size={16} aria-hidden="true" /> Сравнить версии
      </Button>
      <dialog
        ref={dialog}
        className="version-compare"
        aria-label="Сравнение версий BRD"
        onClose={() => setOpen(false)}
      >
        <header>
          <h2>Сравнение версий BRD</h2>
          <Button variant="ghost" onClick={close}>
            <X aria-hidden="true" size={18} /> Закрыть
          </Button>
        </header>
        {open && (
          <Comparison
            key={versions[0]?.version_id}
            versions={versions}
            archivedIds={archivedIds}
            choose={(id) => {
              choose(id);
              close();
            }}
          />
        )}
      </dialog>
    </>
  );
  function close() {
    if (dialog.current?.close) dialog.current.close();
    else {
      dialog.current?.removeAttribute('open');
      setOpen(false);
    }
  }
}

function Comparison({ versions, archivedIds, choose }: Props) {
  const [left, setLeft] = useState(1);
  const [right, setRight] = useState(0);
  const oldVersion = versions[left]!;
  const newVersion = versions[right]!;
  const scope = useTaskScope();
  const before = useQuery(parsedDocumentOptions(scope, oldVersion.version_id));
  const after = useQuery(parsedDocumentOptions(scope, newVersion.version_id));
  const options = versions.map((v, i) => (
    <option key={v.version_id} value={i}>
      {documentVersionLabel(v, versions)}
      {archivedIds.includes(v.version_id) && ' · в архиве'}
    </option>
  ));
  const archived = archivedIds.includes(newVersion.version_id);
  const warnings = [before.data, after.data].some((entry) => entry?.warnings.length);
  return (
    <>
      <div className="compare-pair">
        <label>
          Было
          <select value={left} onChange={(e) => setLeft(Number(e.target.value))}>
            {options}
          </select>
        </label>
        <ArrowRight aria-hidden="true" size={18} />
        <label>
          Стало
          <select value={right} onChange={(e) => setRight(Number(e.target.value))}>
            {options}
          </select>
        </label>
      </div>
      {left <= right ? (
        <p role="alert">Слева выберите более раннюю версию, справа — более позднюю.</p>
      ) : (
        <>
          <div className="compare-intro">
            <p className="notice">
              Сравниваем извлечённый текст. Оформление документа не учитывается.
            </p>
            <TaskLink className="text-link" to={'/documents?version=' + oldVersion.version_id}>
              Открыть v{versions.length - left}
            </TaskLink>
            <TaskLink className="text-link" to={'/documents?version=' + newVersion.version_id}>
              Открыть v{versions.length - right}
            </TaskLink>
          </div>
          {warnings && (
            <p role="alert">При чтении есть предупреждения. Сверьте результат с оригиналами.</p>
          )}
          {before.isError || after.isError ? (
            <p role="alert">
              Не удалось прочитать версии.{' '}
              <Button
                variant="outline"
                onClick={() => {
                  void before.refetch();
                  void after.refetch();
                }}
              >
                Повторить
              </Button>
            </p>
          ) : before.data && after.data ? (
            <Changes key={left + '-' + right} before={before.data.text} after={after.data.text} />
          ) : (
            <p role="status">Сравниваем документы…</p>
          )}
          <footer>
            <small>
              {archived
                ? 'Версия в архиве. Чтобы выбрать её для анализа, восстановите документ или версию в истории.'
                : 'Заменит выбранные версии этого документа. Другие документы останутся выбраны.'}
            </small>
            <Button disabled={archived} onClick={() => choose(newVersion.version_id)}>
              Выбрать v{versions.length - right} для анализа
            </Button>
          </footer>
        </>
      )}
    </>
  );
}

function Changes({ before, after }: TextChange) {
  const changes = useMemo(() => changedPassages(before, after), [before, after]);
  const [count, setCount] = useState(12);
  if (!changes)
    return (
      <p role="status">
        Для подробного сравнения слишком много различий или текста. Откройте версии по отдельности.
      </p>
    );
  if (changes.length === 0) return <p role="status">Извлечённый текст совпадает.</p>;
  return (
    <>
      <p role="status">Изменённых фрагментов — {changes.length}</p>
      <ol className="passage-list">
        {changes.slice(0, count).map((change, i) => (
          <Passage key={i} change={change} />
        ))}
      </ol>
      {count < changes.length && (
        <Button variant="outline" onClick={() => setCount(count + 12)}>
          Ещё изменения
        </Button>
      )}
    </>
  );
}

function Passage({ change }: { change: TextChange }) {
  return (
    <li>
      <div>
        <strong>Было</strong>
        <p>{change.before ? <Words change={change} previous /> : 'Добавлен новый фрагмент'}</p>
      </div>
      <div>
        <strong>Стало</strong>
        <p>
          {change.after ? (
            <Words change={change} previous={false} />
          ) : change.before ? (
            'Фрагмент удалён'
          ) : (
            'Изменены пустые строки'
          )}
        </p>
      </div>
    </li>
  );
}
