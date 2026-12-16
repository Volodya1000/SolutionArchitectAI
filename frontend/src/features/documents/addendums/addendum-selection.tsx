import { useMutation } from '@tanstack/react-query';
import { useState } from 'react';
import {
  useBrdAddendumApi,
  type AddendumCandidate,
  type RefinementPin,
  type DecisionPin,
} from '../../../shared/api/resources/brd-addendums';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { Button } from '../../../shared/ui/button';
import { displayText } from '../../../shared/ui/content/display-text';
import { QueryError } from '../../../shared/ui/feedback/query-error';
import { addendumCommandKey, readAddendumCommand } from './addendum-command';
import { AddendumEditor } from './addendum-editor';

export function AddendumSelection({
  versionId,
  sources: candidates,
}: {
  versionId: string;
  sources: AddendumCandidate[];
}) {
  const sources = candidates.filter((item) => 'decision' in item);
  const refinements = candidates.filter((item) => 'refinement' in item);
  const { taskId } = useTaskScope();
  const [pending, setPending] = useState(() =>
    readAddendumCommand(addendumCommandKey(taskId, versionId)),
  );
  const { prepareAddendum } = useBrdAddendumApi();
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  const prepare = useMutation({
    mutationFn: (pins: { decisions: DecisionPin[]; refinements: RefinementPin[] }) =>
      prepareAddendum(versionId, pins.decisions, pins.refinements),
  });
  function toggle(id: string) {
    const next = new Set(selected);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setSelected(next);
  }
  if (pending)
    return (
      <AddendumEditor
        versionId={versionId}
        basis={sources.filter(({ decision }) =>
          pending.decisions.some((pin) => pin.decision_id === decision.decision_id),
        )}
        refinements={refinements.filter(({ refinement }) =>
          pending.refinements?.some((pin) => pin.refinement_id === refinement.id),
        )}
        initialText={pending.text}
        close={() => setPending(null)}
      />
    );
  if (prepare.data)
    return (
      <AddendumEditor
        versionId={versionId}
        basis={prepare.data.basis}
        refinements={prepare.data.refinements ?? []}
        initialText={prepare.data.text}
        close={() => prepare.reset()}
      />
    );
  if (candidates.length === 0)
    return (
      <p className="notice">
        Для этой версии нет доступных оснований новой записи. Прежние дополнения остаются доступными
        выше. Выберите актуальный BRD и согласуйте редакцию требования или решение.
      </p>
    );
  return (
    <>
      <fieldset className="addendum-selection">
        <legend>Выберите основания</legend>
        {sources.map(({ decision, question }) => (
          <label key={decision.decision_id} htmlFor={`addendum-${decision.decision_id}`}>
            <input
              id={`addendum-${decision.decision_id}`}
              type="checkbox"
              checked={selected.has(decision.decision_id)}
              onChange={() => toggle(decision.decision_id)}
            />
            <span className="sr-only">Выбрать основание</span>
            <span>
              {decision.kind === 'assumption' ? 'Допущение' : 'Ответ'}: {displayText(question.text)}
              <span>{displayText(decision.text)}</span>
            </span>
          </label>
        ))}
        {refinements.map(({ refinement }) => (
          <label key={refinement.id}>
            <input
              type="checkbox"
              checked={selected.has(refinement.id)}
              onChange={() => toggle(refinement.id)}
            />
            <span>
              Согласованная редакция требования: {displayText(refinement.content.text)} · редакция{' '}
              {refinement.revision}
            </span>
          </label>
        ))}
      </fieldset>
      <Button
        disabled={selected.size === 0 || prepare.isPending}
        onClick={() =>
          prepare.mutate({
            decisions: sources
              .filter(({ decision }) => selected.has(decision.decision_id))
              .map(({ decision }) => ({
                decision_id: decision.decision_id,
                revision: decision.revision ?? 1,
              })),
            refinements: refinements
              .filter(({ refinement }) => selected.has(refinement.id))
              .map(({ refinement }) => ({
                refinement_id: refinement.id,
                revision: refinement.revision,
              })),
          })
        }
      >
        {prepare.isPending ? 'Готовим текст…' : 'Подготовить дополнение'}
      </Button>
      {prepare.isError && <QueryError error={prepare.error} retry={() => prepare.reset()} />}
    </>
  );
}
