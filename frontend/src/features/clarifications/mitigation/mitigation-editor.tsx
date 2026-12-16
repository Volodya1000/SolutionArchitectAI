import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useTaskScope } from '../../../shared/api/scope/task-context';
import { useInvalidateClarifications } from '../../../shared/api/queries/use-clarifications';
import {
  mitigationCommandSchema,
  useMitigationApi,
  type MitigationReview,
} from '../../../shared/api/resources/mitigation-reviews';
import { Button } from '../../../shared/ui/button';
import { QueryError } from '../../../shared/ui/feedback/query-error';
import { savedValue } from '../commands/saved-command';
import { usePersistedCommand } from '../commands/use-persisted-command';
import { MitigationFields } from './mitigation-fields';
import { MitigationHistory, MitigationRecord } from './mitigation-history';
import {
  currentSelection,
  matches,
  selectBasis,
  selectReceipt,
  selectionSchema,
  type Selection,
} from './selection';

type Basis = MitigationReview['current'];

export function MitigationEditor({ basis }: { basis: Basis }) {
  const { key } = useTaskScope();
  const api = useMitigationApi();
  const id = basis.risk.id;
  const store = savedValue(`mitigation-draft:${id}`, selectionSchema, key);
  const [selection, setSelection] = useState(() => store.read());
  function save(next: Selection) {
    store.save(next);
    setSelection(next);
  }
  const query = useQuery({
    queryKey: [...key, 'mitigation-review', id],
    queryFn: () => api.read(id),
    enabled: selection !== null,
    retry: false,
    refetchInterval: 3000,
  });
  if (!selection)
    return (
      <Button type="button" variant="outline" onClick={() => save(selectBasis(basis))}>
        {basis.risk.status === 'open' ? 'Изменить меры снижения' : 'История мер снижения'}
      </Button>
    );
  return (
    <section className="mitigation-editor" aria-label="Меры снижения риска">
      {query.isError && (
        <QueryError
          error={query.error}
          retry={() => {
            void query.refetch();
          }}
        />
      )}
      {query.isPending && <p role="status">Загружаем меры снижения…</p>}
      {query.data && (
        <Review selection={selection} save={save} review={query.data} unavailable={query.isError} />
      )}
    </section>
  );
}

type Props = {
  selection: Selection;
  save: (value: Selection) => void;
  review: MitigationReview;
  unavailable: boolean;
};

function Review({ selection, save, review, unavailable }: Props) {
  const api = useMitigationApi();
  const invalidate = useInvalidateClarifications();
  const risk = review.current.risk;
  const last = review.events.at(-1);
  const state = usePersistedCommand({
    key: `mitigation:${risk.id}`,
    schema: mitigationCommandSchema,
    recover: async (id) =>
      (await api.read(risk.id)).events.find((event) => event.operation_id === id) ?? null,
    execute: (command) => api.execute(risk.id, command),
    onSuccess: async (event) => {
      save(selectReceipt(event));
      await invalidate();
    },
    onConflict: invalidate,
  });
  const pending = state.pending;
  const current = matches(selection, review);
  const busy = state.mutation.isPending || state.recovery.isFetching;
  return (
    <>
      <ReviewHeading review={review} selection={selection} />
      {state.mutation.isError && <p role="alert">{state.mutation.error.message}</p>}
      {pending && (
        <Button type="button" disabled={busy} onClick={() => state.submit(pending)}>
          Повторить сохранённую команду
        </Button>
      )}
      <fieldset disabled={busy || !!pending || unavailable}>
        <legend>Рассмотрение мер</legend>
        {current && review.available ? (
          <MitigationFields selection={selection} event={last} save={save} submit={state.submit} />
        ) : (
          <PreviousSelection selection={selection} review={review} save={save} />
        )}
      </fieldset>
      <MitigationHistory events={review.events} />
    </>
  );
}

function PreviousSelection({ selection, review, save }: Omit<Props, 'unavailable'>) {
  return (
    <>
      <p role="alert">
        {review.available
          ? 'Редакция изменилась. Черновик сохранён для копирования.'
          : 'Изменение мер недоступно для этого допущения.'}
      </p>
      <p>
        Выбранная редакция риска №{selection.basis.risk.revision} · допущение №
        {selection.basis.decision.revision} · {selection.basis.decision.text}
      </p>
      <p>Прежние меры · {selection.basis.risk.mitigation}</p>
      <p>Черновик · {selection.content.mitigation}</p>
      <p>{selection.content.rationale}</p>
      <p>{selection.content.scope}</p>
      <p>{selection.reason}</p>
      {review.available && (
        <Button type="button" onClick={() => save(currentSelection(review))}>
          Выбрать текущую редакцию
        </Button>
      )}
    </>
  );
}

function ReviewHeading({ review, selection }: Pick<Props, 'review' | 'selection'>) {
  const risk = review.current.risk;
  const last = review.events.at(-1);
  return (
    <>
      <h4>Риск · редакция {risk.revision}</h4>
      <p>
        Допущение · редакция {review.current.decision.revision} · {review.current.decision.text}
      </p>
      <p>Действующие меры · {risk.mitigation}</p>
      {last && <MitigationRecord event={last} />}
      {review.stale && <p role="alert">Предложение устарело. Риск или допущение изменились.</p>}
      {selection.receipt && selection.receipt === last?.operation_id && (
        <p role="status">Ваша операция сохранена · редакция {last.version}</p>
      )}
    </>
  );
}
