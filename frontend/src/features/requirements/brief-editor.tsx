import { X } from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';
import { ApiError } from '../../shared/api/errors/api-error';
import {
  briefText,
  useBriefReview,
  type BriefMismatch,
  type RequirementBrief,
} from '../../shared/api/resources/requirement-briefs';
import type { Requirement } from '../../shared/api/resources/extractions';
import { Button } from '../../shared/ui/button';
import { groupSources } from '../../shared/ui/labels/group-sources';
import { SourceGroupLabel } from '../../shared/ui/labels/source-group-label';

type BriefProps = {
  requirement: Requirement;
  brief: RequirementBrief;
  runId: string;
};

export function BriefEditor({ requirement, brief, runId }: BriefProps) {
  const [review, setReview] = useState<{
    basis: RequirementBrief;
    trigger: HTMLButtonElement;
  } | null>(null);
  const shortened = briefText(brief);
  return (
    <>
      <button
        type="button"
        className="text-link brief-action"
        aria-haspopup="dialog"
        onClick={(event) => setReview({ basis: brief, trigger: event.currentTarget })}
      >
        {shortened
          ? brief.revision
            ? 'Кратко · Сравнить и изменить'
            : 'Кратко · Сверить с оригиналом'
          : 'Сократить формулировку'}
      </button>
      {review && (
        <ComparisonDialog
          requirement={requirement}
          runId={runId}
          brief={review.basis}
          close={() => {
            setReview(null);
            review.trigger.focus({ preventScroll: true });
          }}
        />
      )}
    </>
  );
}

function warning(mismatch: BriefMismatch) {
  if (mismatch.reason === 'not_shorter') return 'Сделайте формулировку короче оригинала.';
  const terms = mismatch.terms.slice(0, 6).join(', ');
  return (
    'Изменились важные условия, их порядок или число упоминаний. Сохраните их в исходном виде — ' +
    terms +
    (mismatch.terms.length > 6 ? '…' : '.')
  );
}

function requestFailure(error: Error, action: 'suggest' | 'choose') {
  if (error instanceof ApiError && error.status === 409) {
    return 'Формулировка уже изменилась. Закройте окно и снова откройте сравнение.';
  }
  return action === 'suggest'
    ? 'ИИ не смог подготовить вариант. Исходный текст сохранён. Вы можете сократить его вручную.'
    : 'Не удалось сохранить выбор. Проверьте подключение и повторите попытку.';
}

function useComparison(runId: string, brief: RequirementBrief, close: () => void) {
  const { suggest, choose } = useBriefReview(runId, brief);
  const [text, setText] = useState(briefText(brief) ?? brief.suggestion ?? '');
  const [alert, setAlert] = useState('');
  function change(value: string) {
    setText(value);
    setAlert('');
  }
  function generate() {
    setAlert('');
    suggest.mutate(undefined, {
      onSuccess: (result) => {
        if ('reason' in result) setAlert(warning(result));
        else change(result.text);
      },
      onError: (error) => setAlert(requestFailure(error, 'suggest')),
    });
  }
  function save(value: string | null) {
    setAlert('');
    choose.mutate(value, {
      onSuccess: (result) => {
        if ('reason' in result) setAlert(warning(result));
        else close();
      },
      onError: (error) => setAlert(requestFailure(error, 'choose')),
    });
  }
  return {
    change,
    generate,
    save,
    text,
    alert,
    loading: suggest.isPending,
    busy: choose.isPending || suggest.isPending,
  };
}

function ComparisonDialog({
  requirement,
  brief,
  runId,
  close,
}: BriefProps & { close: () => void }) {
  const title = useId();
  const editor = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const { change, generate, save, text, alert, loading, busy } = useComparison(runId, brief, close);
  useEffect(() => {
    const element = dialog.current;
    if (element?.showModal) element.showModal();
    else element?.setAttribute('open', '');
  }, []);
  return (
    <dialog
      className="citation-dialog brief-dialog"
      aria-labelledby={title}
      ref={dialog}
      onClose={close}
    >
      <header>
        <h2 id={title}>Сравнение формулировок</h2>
        <Button
          type="button"
          variant="outline"
          onClick={() => (dialog.current?.close ? dialog.current.close() : close())}
        >
          <X size={18} aria-hidden="true" /> Закрыть
        </Button>
      </header>
      <div className="citation-body">
        <div className="brief-pair">
          <div>
            <div>
              <strong>Оригинал</strong>
              {groupSources(requirement.sources).map(([key, entries]) => (
                <span key={key} className="notice">
                  {' '}
                  · <SourceGroupLabel source={entries[0]!.source} />
                </span>
              ))}
            </div>
            <blockquote>{requirement.original_text}</blockquote>
          </div>
          <div>
            <div className="brief-editor-header">
              <label htmlFor={editor}>Краткая формулировка</label>
              <button type="button" className="text-link" disabled={busy} onClick={generate}>
                {loading ? 'ИИ сокращает…' : 'Предложить с ИИ'}
              </button>
            </div>
            <textarea
              id={editor}
              rows={7}
              readOnly={busy}
              maxLength={8000}
              value={text}
              placeholder="Сократите текст вручную или запросите вариант у ИИ"
              onChange={(event) => change(event.currentTarget.value)}
            />
          </div>
        </div>
        {alert && (
          <p role="alert" className="error-text">
            {alert}
          </p>
        )}
        <p className="notice">
          Сверьте смысл и условия. Краткий текст виден только в реестре. При проектировании
          используется исходное требование.
        </p>
      </div>
      <footer>
        <Button type="button" variant="outline" disabled={busy} onClick={() => save(null)}>
          Оставить оригинал
        </Button>
        <Button type="button" disabled={busy || !text.trim()} onClick={() => save(text.trim())}>
          Использовать краткую версию
        </Button>
      </footer>
    </dialog>
  );
}
