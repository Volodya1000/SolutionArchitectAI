import { useEffect, useRef } from 'react';
import type { CheckRow } from '../../shared/api/resources/formal-checks';
import { Button } from '../../shared/ui/button';
import { OriginalText, ReadableContent } from '../../shared/ui/content/readable-content';
import { displayText } from '../../shared/ui/content/display-text';
import { DiscussButton } from '../clarifications';
import { CheckStatus } from './check-status';
import { CheckSubjects, CheckEvidence } from './check-evidence';
import { readableCheckRevision } from './check-format';

export function CheckDetails({ row, close }: { row: CheckRow; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  const subject = {
    kind: 'architecture_check' as const,
    source: row.evaluated_source,
    run_id: row.run_id,
    check_id: row.id,
  };
  return (
    <dialog
      ref={dialog}
      className="formal-dialog"
      aria-labelledby="formal-check-detail-title"
      onClose={close}
    >
      <div className="formal-dialog-heading">
        <div>
          <p className="eyebrow">
            Формальная проверка · {readableCheckRevision(row.evaluated_source)}
          </p>
          <h2 id="formal-check-detail-title">{displayText(row.title)}</h2>
        </div>
        <Button variant="outline" onClick={() => dialog.current?.close()}>
          Закрыть проверку
        </Button>
      </div>
      <div className="formal-actions">
        <CheckStatus outcome={row.outcome} stale={row.freshness === 'stale'} />
        {row.blocking && (
          <span className="formal-status formal-status-danger">Обязательное условие</span>
        )}
      </div>
      <h3>Что проверено</h3>
      <ReadableContent text={row.details} />
      <h3>Основание</h3>
      <ReadableContent text={row.basis} />
      <h3>Предмет проверки</h3>
      <CheckSubjects subjects={row.subjects} />
      <CheckEvidence sources={row.sources} />
      <div className="formal-actions formal-evidence">
        <DiscussButton subject={subject} label="Обсудить проверку" />
        {row.fix_context.eligible ? (
          <DiscussButton subject={subject} label="Подготовить исправление" openProposal />
        ) : (
          <Button variant="outline" disabled>
            Подготовить исправление
          </Button>
        )}
      </div>
      {!row.fix_context.eligible && (
        <p className="formal-muted">
          {row.fix_context.blocked_reason ??
            'Предложение исправления недоступно по этому основанию. Исторический результат остаётся доступным для обсуждения.'}
        </p>
      )}
      <details className="formal-technical">
        <summary>Технические сведения проверки</summary>
        <p>
          Проверяющий: {row.checker_id} · версия {row.checker_version}
        </p>
        <p>Проверка: {row.id}</p>
        <p>Запуск: {row.run_id}</p>
        <p>SHA-256 входов: {row.input_digest}</p>
        <OriginalText
          text={JSON.stringify(
            {
              source: row.evaluated_source,
              requirement: row.requirement,
              rule: row.rule,
              declaration: row.declaration,
              source_pins: row.source_pins,
            },
            null,
            2,
          )}
          label="Закреплённые входы"
        />
      </details>
    </dialog>
  );
}
