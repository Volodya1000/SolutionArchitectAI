import { useState, type ReactNode } from 'react';
import type { DraftView } from '../../shared/api/resources/architecture-entry';
import { displayText, sameDisplayText } from '../../shared/ui/content/display-text';
import { useDocumentVersionLabel } from '../../shared/ui/labels/use-document-version-label';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { Button } from '../../shared/ui/button';

type Requirement = NonNullable<DraftView['model']>['requirements'][number];
type Pin = Requirement['evidence'][number];

function titleOf(req: Requirement, index: number) {
  const original = displayText(req.original_text);
  const code =
    req.code || /^([A-ZА-ЯЁ][A-ZА-ЯЁ0-9]{0,11}-[0-9]{1,5})(?=[\s:.)])/u.exec(original)?.[1];
  const full = displayText(req.normalized_text) || original;
  const text =
    code && full.startsWith(code) ? full.slice(code.length).replace(/^[.:)]?\s+/u, '') : full;
  return { code: code ?? `Требование №${String(index + 1)}`, text: text || full };
}

function RequirementCard({
  req,
  index,
  omitText = false,
}: {
  req: Requirement;
  index: number;
  omitText?: boolean;
}) {
  const { code, text } = titleOf(req, index);
  const names = [...new Set(req.evidence.map((item) => item.original_name).filter(Boolean))];
  return (
    <>
      <span className="check-source-meta">
        <strong>{code}</strong> · ред. {req.revision}
        {names.length > 0 && <> · {names.join(', ')}</>}
      </span>
      {!omitText && <span>{text}</span>}
    </>
  );
}

function SourceLink({ pin }: { pin: Pin }) {
  const { version, label } = useDocumentVersionLabel(pin.version_id);
  const query = new URLSearchParams({ version: pin.version_id, fragment: pin.fragment_id ?? '' });
  return (
    <TaskLink
      className="text-link"
      target="_blank"
      rel="noreferrer"
      to={'/documents?' + query.toString()}
    >
      Сверить с документом · {version.data ? label : pin.original_name || 'Исходный фрагмент'}
    </TaskLink>
  );
}

function QuoteContext({ text, quote }: { text: string; quote: string }) {
  const at = text.indexOf(quote);
  if (at < 0) return <mark>{quote}</mark>;
  return (
    <>
      {text.slice(0, at)}
      <mark>{quote}</mark>
      {text.slice(at + quote.length)}
    </>
  );
}

function Choices<T extends { id: string }>({
  items,
  searchLabel,
  searchable,
  choose,
  render,
}: {
  items: readonly T[];
  searchLabel: string;
  searchable: (item: T, index: number) => string;
  choose: (id: string) => void;
  render: (item: T, index: number) => ReactNode;
}) {
  const [filter, setFilter] = useState('');
  const query = filter.trim().toLocaleLowerCase('ru');
  const matches = items
    .map((item, index) => ({ item, index }))
    .filter(
      ({ item, index }) =>
        !query || searchable(item, index).toLocaleLowerCase('ru').includes(query),
    );
  return (
    <>
      <input
        type="search"
        aria-label={searchLabel}
        placeholder={searchLabel}
        value={filter}
        onChange={(event) => setFilter(event.currentTarget.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter') event.preventDefault();
        }}
      />
      {matches.length === 0 && (
        <p role="status">Совпадений нет. Измените запрос или очистите поиск.</p>
      )}
      <div className="check-options">
        {matches.map(({ item, index }) => (
          <button
            key={item.id}
            type="button"
            className="check-option"
            onClick={() => choose(item.id)}
          >
            {render(item, index)}
          </button>
        ))}
      </div>
    </>
  );
}

function searchRequirement(item: Requirement, index: number) {
  const evidence = item.evidence.flatMap((pin) => [pin.quote, pin.original_name, pin.section]);
  return [titleOf(item, index).code, item.original_text, item.normalized_text, ...evidence].join(
    ' ',
  );
}

export function RequirementFields({
  items,
  req,
  pin,
  choose,
  select,
}: {
  items: readonly Requirement[];
  req: Requirement | undefined;
  pin: Pin | undefined;
  choose: (id: string) => void;
  select: (id: string) => void;
}) {
  const single = req?.evidence.length === 1 ? req.evidence[0] : undefined;
  const quote = (pin ?? single)?.quote;
  const duplicate = req && quote && sameDisplayText(req.normalized_text, quote);
  return (
    <>
      <fieldset>
        <legend>
          <span aria-hidden="true">1</span> Требование
        </legend>
        {req ? (
          <div className="check-choice">
            <RequirementCard req={req} index={items.indexOf(req)} omitText={Boolean(duplicate)} />
            <Button type="button" variant="ghost" onClick={() => choose('')}>
              Сменить требование
            </Button>
          </div>
        ) : items.length ? (
          <Choices
            items={items}
            searchLabel="Найти требование"
            searchable={searchRequirement}
            choose={choose}
            render={(item, index) => <RequirementCard req={item} index={index} />}
          />
        ) : (
          <p>
            В редакции нет требований. Примите требования в черновик на странице проектирования.
          </p>
        )}
      </fieldset>
      <fieldset>
        <legend>
          <span aria-hidden="true">2</span> Точная цитата
        </legend>
        {req ? (
          <Evidence key={req.id} req={req} pin={pin} select={select} />
        ) : (
          <p>Выберите требование, чтобы увидеть его источники.</p>
        )}
      </fieldset>
    </>
  );
}

function Evidence({
  req,
  pin,
  select,
}: {
  req: Requirement;
  pin: Pin | undefined;
  select: (id: string) => void;
}) {
  const evidence = req.evidence.filter((source) => source.quote?.trim());
  if (pin?.quote)
    return (
      <div className="check-choice">
        <blockquote>
          <QuoteContext text={req.original_text} quote={pin.quote} />
        </blockquote>
        {pin.fragment_id ? (
          <SourceLink pin={pin} />
        ) : (
          <p>Для этой цитаты нет ссылки на фрагмент.</p>
        )}
        {evidence.length > 1 && (
          <Button type="button" variant="ghost" onClick={() => select('')}>
            Сменить цитату
          </Button>
        )}
      </div>
    );
  if (evidence.length === 0)
    return <p>У требования нет точной цитаты. Выберите другое требование или уточните источник.</p>;
  return (
    <Choices
      items={evidence}
      searchLabel="Найти цитату"
      searchable={(item) => [item.original_name, item.quote, item.section].join(' ')}
      choose={select}
      render={(item, index) => (
        <>
          <strong>
            {item.original_name || 'Фрагмент'} · №{index + 1}
          </strong>
          <span>
            <QuoteContext text={req.original_text} quote={item.quote ?? ''} />
          </span>
        </>
      )}
    />
  );
}
