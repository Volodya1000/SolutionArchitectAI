import { Button } from '../../../shared/ui/button';
import type {
  MitigationCommand,
  MitigationEvent,
} from '../../../shared/api/resources/mitigation-reviews';
import { editCommand, type Selection } from './selection';

type Props = {
  selection: Selection;
  event: MitigationEvent | undefined;
  save: (value: Selection) => void;
  submit: (command: MitigationCommand) => void;
};

export function MitigationFields({ selection, event, save, submit }: Props) {
  const { content, proposalId } = selection;
  const original = event?.proposal.content;
  const modified =
    content.mitigation !== original?.mitigation ||
    content.scope !== original.scope ||
    content.rationale !== original.rationale;
  const valid =
    Object.values(content).every((value) => value.trim()) &&
    content.mitigation.trim() !== selection.basis.risk.mitigation;
  return (
    <div className="clarification-form">
      <p>До · {selection.basis.risk.mitigation}</p>
      <p>
        Подтверждение изменит только меры снижения. Риск останется открытым, допущение требует
        отдельной проверки.
      </p>
      <label className="field-label">
        Новые меры снижения
        <textarea
          maxLength={16000}
          value={content.mitigation}
          onChange={(e) =>
            save({ ...selection, content: { ...content, mitigation: e.target.value } })
          }
        />
      </label>
      <label className="field-label">
        Обоснование мер
        <textarea
          maxLength={16000}
          value={content.rationale}
          onChange={(e) =>
            save({ ...selection, content: { ...content, rationale: e.target.value } })
          }
        />
      </label>
      <label className="field-label">
        Область применения мер
        <textarea
          maxLength={16000}
          value={content.scope}
          onChange={(e) => save({ ...selection, content: { ...content, scope: e.target.value } })}
        />
      </label>
      <Button
        type="button"
        disabled={!valid || !modified}
        onClick={() => submit(editCommand(selection, 'edit'))}
      >
        {proposalId ? 'Уточнить меры' : 'Предложить меры'}
      </Button>
      {proposalId && (
        <Decision selection={selection} modified={modified} save={save} submit={submit} />
      )}
    </div>
  );
}

function Decision({
  selection,
  modified,
  save,
  submit,
}: Omit<Props, 'event'> & { modified: boolean }) {
  return (
    <>
      {modified && <p className="notice">Для подтверждения сначала сохраните уточнение мер.</p>}
      <Button
        type="button"
        disabled={modified}
        onClick={() => submit(editCommand(selection, 'confirm'))}
      >
        Подтвердить меры снижения
      </Button>
      <label className="field-label">
        Причина отказа от мер
        <textarea
          maxLength={16000}
          value={selection.reason}
          onChange={(e) => save({ ...selection, reason: e.target.value })}
        />
      </label>
      <Button
        type="button"
        variant="outline"
        disabled={!selection.reason.trim()}
        onClick={() => submit(editCommand(selection, 'reject'))}
      >
        Отклонить меры
      </Button>
    </>
  );
}
