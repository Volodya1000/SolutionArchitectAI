import { FormFields } from '../../shared/ui/forms/form-fields';
import { useEffect, useRef, useState } from 'react';
import type {
  CheckEvidenceSource,
  CheckJournal,
  CheckRisk,
} from '../../shared/api/resources/formal-checks';
import {
  confirmRiskVerification,
  confirmRiskVerificationSchema,
  formalCheckError,
} from '../../shared/api/resources/formal-checks';
import { diagramSourceKey } from '../../shared/api/resources/diagrams';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { Button } from '../../shared/ui/button';
import { ReadableContent } from '../../shared/ui/content/readable-content';
import { useCheckCommand } from './use-check-command';
import { CheckCommandStatus } from './check-command-status';
import { EvidenceFields } from './evidence-fields';
import { selectedEvidence, useEvidenceDraft } from './evidence-state';
import { ProtocolPicker } from './protocol-picker';
import { useProtocolSources } from './protocol-sources';
import { checkDate } from './check-format';

export function RiskVerificationForm({
  journal,
  risk,
  close,
  refresh,
}: {
  journal: CheckJournal;
  risk: CheckRisk;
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
      aria-labelledby="formal-risk-verification-title"
      onClose={close}
    >
      <div className="formal-dialog-heading">
        <h2 id="formal-risk-verification-title">Проверка допущения по протоколу</h2>
        <Button variant="outline" onClick={() => dialog.current?.close()}>
          Закрыть проверку допущения
        </Button>
      </div>
      <ReadableContent text={risk.consequences} />
      <RiskVerificationCommand journal={journal} risk={risk} refresh={refresh} />
    </dialog>
  );
}

function RiskVerificationCommand({
  journal,
  risk,
  refresh,
}: {
  journal: CheckJournal;
  risk: CheckRisk;
  refresh: () => Promise<unknown>;
}) {
  const { taskId } = useTaskScope();
  const key = `risk-verification:${taskId}:${diagramSourceKey(journal.source)}:${risk.id}:${risk.analysis_digest}`;
  const { draft, update } = useEvidenceDraft(`${key}:draft`);
  const [confirmed, setConfirmed] = useState(false);
  const protocol = useProtocolSources(draft);
  const sources = uniqueSources(journal.available_evidence_sources, protocol.data ?? []);
  const evidence = selectedEvidence(draft, journal.available_subjects, sources);
  const command = useCheckCommand({
    key: `${key}:command`,
    schema: confirmRiskVerificationSchema,
    execute: (input) => confirmRiskVerification(taskId, input),
    onSuccess: refresh,
  });
  const change = (values: Parameters<typeof update>[0]) => {
    update(values);
    setConfirmed(false);
  };
  const hasProtocol =
    draft.versionId !== '' &&
    evidence.sources.some((entry) => entry.pin.version_id === draft.versionId);
  const valid =
    confirmed && draft.basis.trim().length > 0 && evidence.subjects.length > 0 && hasProtocol;
  const submit = () =>
    command.mutation.mutate({
      operation_id: crypto.randomUUID(),
      source: journal.source,
      risk: {
        id: risk.id,
        decision_id: risk.decision_id,
        analysis_run_id: risk.analysis_run_id,
        cycle: risk.cycle,
        analysis_digest: risk.analysis_digest,
      },
      evidence: {
        subjects: evidence.subjects,
        basis: draft.basis.trim(),
        source_pins: evidence.sources.map((entry) => entry.pin),
      },
      confirm_verification: true,
    });
  return (
    <div className="formal-form">
      <FormFields
        disabled={command.blocked || command.mutation.isSuccess || !journal.is_current_snapshot}
        legend="Протокол, область и решение человека"
      >
        <ProtocolPicker draft={draft} update={change} />
        <ProtocolNotice loading={protocol.isLoading} error={protocol.error} />
        <EvidenceFields
          subjects={journal.available_subjects}
          sources={sources}
          draft={draft}
          update={change}
        />
        <label className="formal-checkbox">
          <input
            type="checkbox"
            checked={confirmed}
            onChange={(event) => setConfirmed(event.target.checked)}
          />
          Подтверждаю проверку этого допущения по выбранному протоколу и указанному основанию
        </label>
        <p className="formal-muted">
          Нужен фактический результат проверки. Ручное покрытие требования и успешные формальные
          проверки не заменяют протокол. Исходный анализ и его риск сохраняются в истории.
        </p>
        <Button disabled={!valid} onClick={submit}>
          Сохранить проверку допущения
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
          Проверка допущения сохранена · {command.mutation.data.evidence.actor_name} ·{' '}
          {checkDate(command.mutation.data.evidence.created_at)}
        </p>
      )}
      {!journal.is_current_snapshot && (
        <p className="formal-muted">
          Это исторический снимок. Новая проверка допущения доступна по текущему основанию.
        </p>
      )}
    </div>
  );
}

function uniqueSources(
  left: CheckEvidenceSource[],
  right: CheckEvidenceSource[],
): CheckEvidenceSource[] {
  return [...new Map([...left, ...right].map((source) => [source.pin.id, source])).values()];
}

function ProtocolNotice({ loading, error }: { loading: boolean; error: Error | null }) {
  if (loading) return <p role="status">Проверяем привязку выбранной версии источника…</p>;
  return error ? <p role="alert">{formalCheckError(error)}</p> : null;
}
