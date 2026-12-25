import { CircleAlert } from 'lucide-react';
import type { MemoryEntry } from '../../shared/api/resources/decision-memory';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { reviewBasis } from './decision-basis';
import type { DecisionBasis } from './use-decision-basis';

type Review = ReturnType<typeof reviewBasis>;

export function DecisionSources({
  entry,
  basis,
  compact = false,
}: {
  entry: MemoryEntry;
  basis: DecisionBasis;
  compact?: boolean;
}) {
  const review = reviewBasis(entry, basis);
  const labels = review.documents.map((item) => item.label).filter(Boolean);
  if (!review.needsReview && (compact || !(labels.length || review.comparison))) return null;
  return (
    <section
      className={'decision-basis' + (review.needsReview ? ' decision-basis-attention' : '')}
      aria-label="Актуальность оснований"
    >
      {review.needsReview && (
        <strong>
          <CircleAlert size={16} aria-hidden="true" /> Нужна проверка
        </strong>
      )}
      {labels.length > 0 && <div>Источники решения · {labels.join(', ')}</div>}
      {!compact && <ReviewDetails review={review} basis={basis} />}
    </section>
  );
}

function ReviewDetails({ review, basis }: { review: Review; basis: DecisionBasis }) {
  return (
    <>
      {review.documents.map(
        (item) =>
          item.newer && (
            <p key={item.id}>
              Есть более новая версия этого файла — {item.newer}.{' '}
              {item.changed
                ? 'Сохранённое решение опирается на прежний текст.'
                : 'Содержимое совпадает.'}{' '}
              <TaskLink to={'/documents?compare=' + item.fileId}>
                {item.compareLastTwo ? 'Сравнить версии' : 'Сравнить две последние версии'}
              </TaskLink>
            </p>
          ),
      )}
      {review.model && (
        <p>
          У текущей модели другие источники.{' '}
          <TaskLink to={'/requirements?run=' + review.model.id}>
            Требования модели · {review.model.label}
          </TaskLink>
        </p>
      )}
      {review.comparison && <SourceComparison review={review} />}
      {(review.needsReview || review.changes.length > 0) && (
        <ReviewAction review={review} basis={basis} />
      )}
    </>
  );
}

function SourceComparison({ review }: { review: Review }) {
  const target = review.comparison;
  if (!target) return null;
  return (
    <>
      <p>
        {target.differentModel
          ? 'В этой модели приняты другие исходные версии. '
          : 'Модель опирается на другой анализ. Новые требования в неё не перенесены. '}
        <TaskLink to={'/requirements?run=' + target.id}>
          {target.differentModel ? 'Требования модели' : 'Последний анализ'} · {target.label}
        </TaskLink>
      </p>
      {review.changes.length > 0 && (
        <details>
          <summary>Сравнить требования · {review.changes.length}</summary>
          {review.changes.some((item) => !item.sameFile) && (
            <p>
              В разных документах совпали коды. Перед переносом нужна проверка смысла требований.
            </p>
          )}
          {review.changes.map((item) => (
            <section
              key={item.code}
              className="decision-change"
              aria-label={'Сравнение ' + item.code}
            >
              <div>
                <strong>Когда приняли решение</strong>
                <ChangedText text={item.before} peer={item.after} />
              </div>
              <div>
                <strong>{target.differentModel ? 'В модели' : 'В последнем анализе'}</strong>
                <ChangedText text={item.after} peer={item.before} />
              </div>
            </section>
          ))}
        </details>
      )}
    </>
  );
}

function tokens(text: string) {
  return text.match(/[\p{L}\p{N}]+|[^\p{L}\p{N}]+/gu) ?? [];
}

// Keep both exact source texts. Mark the differing range without splitting a
// word or a port number into an identical digit sequence and a single new digit.
function ChangedText({ text, peer }: { text: string; peer: string }) {
  const own = tokens(text);
  const other = tokens(peer);
  const limit = Math.min(own.length, other.length);
  let start = 0;
  let end = 0;
  while (start < limit && own[start] === other[start]) start += 1;
  while (end < limit - start && own.at(-end - 1) === other.at(-end - 1)) end += 1;
  return (
    <p>
      {own.slice(0, start).join('')}
      <mark>{own.slice(start, own.length - end).join('')}</mark>
      {own.slice(own.length - end).join('')}
    </p>
  );
}

function ReviewAction({ review, basis }: { review: Review; basis: DecisionBasis }) {
  const selected = basis.selection;
  if (review.comparison && selected?.id === review.comparison.id) {
    if (
      selected.status !== 'completed' ||
      !selected.coverage_complete ||
      selected.resume_pending ||
      selected.blocking_questions_count
    )
      return (
        <TaskLink to={'/requirements?run=' + selected.id}>Проверить новые требования</TaskLink>
      );
    const query = new URLSearchParams({
      run: selected.id,
      cycle: String(selected.cycle),
      resume: String(selected.resume_version),
    });
    return (
      <TaskLink to={'/proposals?' + query.toString()}>
        Пересмотреть решение по новым требованиям
      </TaskLink>
    );
  }
  return review.documents.some((item) => item.changed) && !review.comparison ? (
    <TaskLink to="/documents">Проверить новую версию документа</TaskLink>
  ) : (
    <TaskLink to="/proposals">Перейти к пересмотру решения</TaskLink>
  );
}
