import { FormFields } from '../../shared/ui/forms/form-fields';
import { useEffect, useRef, useState } from 'react';
import type { CheckJournal, CheckRequirement } from '../../shared/api/resources/formal-checks';
import { confirmCoverage, confirmCoverageSchema } from '../../shared/api/resources/formal-checks';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { diagramSourceKey } from '../../shared/api/resources/diagrams';
import { Button } from '../../shared/ui/button';
import { ReadableContent } from '../../shared/ui/content/readable-content';
import { useCheckCommand } from './use-check-command';
import { CheckCommandStatus } from './check-command-status';
import { EvidenceFields } from './evidence-fields';
import { selectedEvidence, useEvidenceDraft } from './evidence-state';
import { checkDate } from './check-format';

export function CoverageForm({
  journal,
  requirement,
  close,
  refresh,
}: {
  journal: CheckJournal;
  requirement: CheckRequirement;
  close: () => void;
  refresh: () => Promise<unknown>;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  return (
    <dialog
      ref={dialog}
      className="formal-dialog"
      aria-labelledby="formal-coverage-title"
      onClose={close}
    >
      <div className="formal-dialog-heading">
        <h2 id="formal-coverage-title">Ручное покрытие требования</h2>
        <Button variant="outline" onClick={() => dialog.current?.close()}>
          Закрыть покрытие
        </Button>
      </div>
      <p>
        {requirement.code} · редакция требования {requirement.revision}
      </p>
      <ReadableContent text={requirement.text} />
      <CoverageCommand journal={journal} requirement={requirement} refresh={refresh} />
    </dialog>
  );
}

function CoverageCommand({
  journal,
  requirement,
  refresh,
}: {
  journal: CheckJournal;
  requirement: CheckRequirement;
  refresh: () => Promise<unknown>;
}) {
  const { taskId } = useTaskScope();
  const key = `manual-coverage:${taskId}:${diagramSourceKey(journal.source)}:${requirement.id}:${requirement.revision}`;
  const { draft, update } = useEvidenceDraft(`${key}:draft`);
  const [confirmed, setConfirmed] = useState(false);
  const command = useCheckCommand({
    key: `${key}:command`,
    schema: confirmCoverageSchema,
    execute: (input) => confirmCoverage(taskId, input),
    onSuccess: refresh,
  });
  const evidence = selectedEvidence(
    draft,
    journal.available_subjects,
    journal.available_evidence_sources,
  );
  const valid =
    confirmed &&
    draft.basis.trim().length > 0 &&
    evidence.subjects.length > 0 &&
    evidence.sources.length > 0;
  return (
    <div className="formal-form">
      <FormFields
        disabled={command.blocked || command.mutation.isSuccess || !journal.is_current_snapshot}
        legend="Основание и область ручного подтверждения"
      >
        <EvidenceFields
          subjects={journal.available_subjects}
          sources={journal.available_evidence_sources}
          draft={draft}
          update={(values) => {
            update(values);
            setConfirmed(false);
          }}
        />
        <label className="formal-checkbox">
          <input
            type="checkbox"
            checked={confirmed}
            onChange={(event) => setConfirmed(event.target.checked)}
          />
          Подтверждаю покрытие этого требования выбранными объектами и связями по указанному
          основанию
        </label>
        <p className="formal-muted">
          Автор и время фиксируются сервером. Это ручное решение, а не успешная автоматическая
          проверка. Риски и согласование не изменяются.
        </p>
        <Button
          disabled={!valid}
          onClick={() =>
            command.mutation.mutate({
              operation_id: crypto.randomUUID(),
              source: journal.source,
              requirement: { id: requirement.id, revision: requirement.revision },
              subjects: evidence.subjects,
              basis: draft.basis.trim(),
              source_ids: evidence.sources.map((source) => source.pin.id),
              confirm_coverage: true,
              assumption_decision_id: null,
            })
          }
        >
          Сохранить ручное покрытие
        </Button>
      </FormFields>
      <CheckCommandStatus
        error={command.mutation.error}
        pending={command.pending !== null}
        running={command.mutation.isPending}
        replay={() => {
          if (command.pending) command.mutation.mutate(command.pending);
        }}
      />
      {command.mutation.data && (
        <p role="status">
          Ручное покрытие сохранено · {command.mutation.data.actor_name} ·{' '}
          {checkDate(command.mutation.data.created_at)}
        </p>
      )}
      {!journal.is_current_snapshot && (
        <p className="formal-muted">
          Это историческая редакция. Новое подтверждение доступно по текущему основанию.
        </p>
      )}
    </div>
  );
}
