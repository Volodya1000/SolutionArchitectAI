import type { Refinement } from '../../../shared/api/resources/requirement-refinements';
import { QueryError } from '../../../shared/ui/feedback/query-error';
import type { DraftFields } from '../creation/proposal-draft';
import {
  ApprovedRequirement,
  AddendumSnapshot,
  DiscussionDecisions,
  PendingWork,
} from './discussion-basis';
import {
  availableDecisions,
  chosenAddendum,
  type Selection,
  type useDiscussionAddenda,
} from './discussion-draft';

export function DiscussionFields({
  refinement,
  lists,
  draft,
  setDraft,
}: { refinement: Refinement; lists: ReturnType<typeof useDiscussionAddenda> } & DraftFields) {
  const selection = draft.discussion;
  if (!selection) return null;

  const change = (discussion: Selection) => setDraft({ ...draft, discussion, confirmed: null });
  return (
    <>
      <ApprovedRequirement refinement={refinement} />
      <DiscussionDecisions
        decisions={availableDecisions(refinement)}
        selection={selection}
        onChange={change}
      />
      <AddendumChoice lists={lists} selection={selection} change={change} />
      <PendingWork analysis={refinement.basis.analysis} />
    </>
  );
}

function AddendumChoice({
  lists,
  selection,
  change,
}: {
  lists: ReturnType<typeof useDiscussionAddenda>;
  selection: Selection;
  change: (selection: Selection) => void;
}) {
  const { options, failure, loading } = lists;
  const selected = chosenAddendum(options, selection);
  const missing = selection.addendum_id && !selected;
  return (
    <>
      <label>
        Дополнение к BRD
        <select
          value={selection.addendum_id ?? ''}
          onChange={(event) => {
            const next = options.find((item) => item.id === event.target.value);
            change({
              ...selection,
              addendum_id: next?.id ?? null,
              addendum_sha256: next?.sha256 ?? null,
            });
          }}
        >
          <option value="">Без дополнения</option>
          {options.map((item) => (
            <option key={item.id} value={item.id}>
              {new Date(item.created_at).toLocaleString('ru-RU')} · {item.author} ·{' '}
              {item.sha256.slice(0, 12)}
            </option>
          ))}
          {missing && (
            <option value={selection.addendum_id ?? ''}>
              Выбранная версия · {selection.addendum_sha256}
            </option>
          )}
        </select>
      </label>
      {loading && <p role="status">Проверяем версии дополнения…</p>}
      {failure && <QueryError error={failure.error} retry={() => void failure.refetch()} />}
      {selected && <AddendumSnapshot addendum={selected} />}
      {missing && !loading && (
        <p role="alert">
          Выбранное дополнение недоступно или изменилось. Проверьте версию и контрольную сумму.
        </p>
      )}
    </>
  );
}
