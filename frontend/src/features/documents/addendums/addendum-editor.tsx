import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import {
  useBrdAddendumApi,
  type AddendumBasis,
  type RefinementBasis,
  type SaveBrdAddendum,
} from '../../../shared/api/resources/brd-addendums';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { Button } from '../../../shared/ui/button';
import { QueryError } from '../../../shared/ui/feedback/query-error';
import { RefinementEvidence } from './refinement-basis';
import { AddendumEvidence } from './addendum-basis';
import {
  addendumCommandKey,
  claimAddendumCommand,
  clearAddendumCommand,
  readAddendumCommand,
} from './addendum-command';

export function AddendumEditor({
  versionId,
  basis,
  initialText,
  refinements = [],
  close,
}: {
  versionId: string;
  basis: AddendumBasis[];
  initialText: string;
  refinements?: RefinementBasis[];
  close: () => void;
}) {
  const scope = useTaskScope();
  const storageKey = addendumCommandKey(scope.taskId, versionId);
  const [saved, setSaved] = useState(() => readAddendumCommand(storageKey));
  const textarea = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    textarea.current?.focus();
  }, []);
  const [text, setText] = useState(() => (saved ? saved.text : initialText));
  const { saveAddendum } = useBrdAddendumApi();
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: async (command: SaveBrdAddendum) => {
      if (!(await claimAddendumCommand(storageKey, command))) {
        throw new Error(
          'В другой вкладке ещё уточняется результат сохранения. Ваш черновик не отправлен. Завершите сохранение в той вкладке, затем повторите.',
        );
      }
      setSaved(command);
      return saveAddendum(versionId, command);
    },
    onSuccess: async (_result, command) => {
      await clearAddendumCommand(storageKey, command.operation_id);
      await client.invalidateQueries({ queryKey: [...scope.key, 'addendums', versionId] });
      close();
    },
  });
  function submit() {
    const command = saved ?? {
      operation_id: crypto.randomUUID(),
      text,
      refinements: refinements.map(({ refinement }) => ({
        refinement_id: refinement.id,
        revision: refinement.revision,
      })),
      decisions: basis.map(({ decision }) => ({
        decision_id: decision.decision_id,
        revision: decision.revision ?? 1,
      })),
    };
    save.mutate(command);
  }
  const locked = save.isPending || saved !== null;
  return (
    <section className="addendum-editor" aria-label="Редактирование дополнения">
      <h3>Текст дополнения</h3>
      <p className="notice">
        Проверьте формулировки. Сохранение закрепит ваш текст и выбранные основания у этой версии
        BRD.
      </p>
      <label htmlFor="brd-addendum-text">Текст уточнения</label>
      <textarea
        id="brd-addendum-text"
        ref={textarea}
        rows={9}
        maxLength={50000}
        value={text}
        disabled={locked}
        onChange={(event) => setText(event.target.value)}
      />
      <details>
        <summary>Основания и цитаты ({basis.length + refinements.length})</summary>
        <AddendumEvidence basis={basis} versionId={versionId} />
        <RefinementEvidence basis={refinements} />
      </details>
      {save.isError && <QueryError error={save.error} retry={submit} />}
      {saved && !save.isPending && (
        <p className="notice">
          Команда подготовлена к повтору. Она сохранит тот же текст один раз, в том числе после
          потери ответа.
        </p>
      )}
      {save.isError && (
        <Button
          variant="outline"
          onClick={() => {
            if (saved) void clearAddendumCommand(storageKey, saved.operation_id);
            setSaved(null);
            save.reset();
          }}
        >
          Вернуться к редактированию
        </Button>
      )}
      <div className="button-row">
        <Button disabled={!text.trim() || save.isPending} onClick={submit}>
          {save.isPending ? 'Сохраняем…' : saved ? 'Повторить сохранение' : 'Сохранить дополнение'}
        </Button>
        <Button variant="outline" disabled={locked} onClick={close}>
          Отмена
        </Button>
      </div>
    </section>
  );
}
