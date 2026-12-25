import { useMemo, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ArrowRight, GitCompare, X } from 'lucide-react';
import {
  categories,
  type ExtractionSummary,
  type Requirement,
} from '../../shared/api/resources/extractions';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { extractionOptions } from '../../shared/api/queries/extraction-queries';
import { AnalysisOption } from '../../shared/ui/labels/analysis-option';
import { SourceGroupLabel } from '../../shared/ui/labels/source-group-label';
import { Button } from '../../shared/ui/button';
import { Words, type TextChange } from '../../shared/ui/content/word-diff';
import { CitationLink } from './citation-link';
import { compareRequirements, type RegisterDifference } from './compare-requirements';
import '../../shared/ui/content/comparison.css';
import './register-comparison.css';

type Props = { runs: ExtractionSummary[]; selectedId: string | undefined };
const labels = {
  changed: 'Изменено',
  same: 'Без изменений',
  onlyBefore: 'Только в первом',
  onlyAfter: 'Только во втором',
  ambiguous: 'Без надёжной пары',
} as const;

export function RegisterComparison({ runs, selectedId }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const candidates = runs.filter(
    (run) => run.status === 'completed' || run.status === 'waiting_input',
  );
  if (candidates.length < 2) return null;
  return (
    <>
      <Button
        variant="outline"
        onClick={() => {
          setOpen(true);
          dialog.current?.showModal();
        }}
      >
        <GitCompare aria-hidden="true" size={16} />
        Сравнить требования
      </Button>
      <dialog
        ref={dialog}
        className="version-compare compare-register"
        aria-label="Сравнение требований"
        onClose={() => setOpen(false)}
      >
        <header>
          <h2>Сравнение требований</h2>
          <Button variant="ghost" onClick={() => dialog.current?.close()}>
            <X aria-hidden="true" size={18} />
            Закрыть
          </Button>
        </header>
        {open && <SelectRuns runs={candidates} selectedId={selectedId} />}
      </dialog>
    </>
  );
}

function SelectRuns({ runs, selectedId }: Props) {
  const active = runs.findIndex((r) => r.id === selectedId);
  const second = active >= 0 && active < runs.length - 1 ? active : 0;
  const [left, setLeft] = useState(runs[active === runs.length - 1 ? active : second + 1]!.id);
  const [right, setRight] = useState(runs[active === runs.length - 1 ? active - 1 : second]!.id);
  const options = runs.map((run) => <AnalysisOption key={run.id} run={run} />);
  return (
    <>
      <div className="compare-pair">
        <label>
          Первый анализ
          <select value={left} onChange={(e) => setLeft(e.target.value)}>
            {options}
          </select>
        </label>
        <ArrowRight size={18} aria-hidden="true" />
        <label>
          Второй анализ
          <select value={right} onChange={(e) => setRight(e.target.value)}>
            {options}
          </select>
        </label>
      </div>
      <p className="compare-intro">
        Сравниваем исходные формулировки и категории до уточнений. Пары определяем по документу и
        уникальному коду требования.
      </p>
      {left === right ? (
        <p role="status">Выберите два разных анализа.</p>
      ) : (
        <Results key={left + right} left={left} right={right} />
      )}
    </>
  );
}

function Results({ left, right }: { left: string; right: string }) {
  const scope = useTaskScope();
  const before = useQuery(extractionOptions(scope, left));
  const after = useQuery(extractionOptions(scope, right));
  const rows = useMemo(
    () => compareRequirements(before.data?.requirements ?? [], after.data?.requirements ?? []),
    [before.data, after.data],
  );
  const [showSame, toggle] = useState(false);
  const [limit, more] = useState(12);
  if (before.isError || after.isError)
    return (
      <p role="alert">
        Не удалось загрузить требования.{' '}
        <Button
          variant="outline"
          onClick={() => {
            void before.refetch();
            void after.refetch();
          }}
        >
          Повторить
        </Button>
      </p>
    );
  if (!before.data || !after.data) return <p role="status">Загружаем оба анализа…</p>;
  if (!rows.length) return <p role="status">В обоих анализах нет извлечённых требований.</p>;
  const visible = rows.filter((row) => showSame || row.state !== 'same');
  return (
    <>
      <div className="register-counts" role="status">
        {Object.entries(labels).map(([kind, label]) => {
          const count = rows.filter((row) => row.state === kind).length;
          return count ? (
            <span key={kind}>
              {label} · {count}
            </span>
          ) : null;
        })}
      </div>
      {rows.some((row) => row.state === 'same') && (
        <label className="register-show-same">
          <input type="checkbox" checked={showSame} onChange={(e) => toggle(e.target.checked)} />{' '}
          Показать без изменений
        </label>
      )}
      <ol className="passage-list">
        {visible.slice(0, limit).map((row) => (
          <Pair
            key={(row.before?.id ?? '') + '-' + (row.after?.id ?? '')}
            row={row}
            left={left}
            right={right}
          />
        ))}
      </ol>
      {visible.length > limit && (
        <Button variant="outline" onClick={() => more(limit + 12)}>
          Показать ещё
        </Button>
      )}
    </>
  );
}

function Pair({ row, left, right }: { row: RegisterDifference; left: string; right: string }) {
  const change: TextChange = {
    before: row.before?.original_text ?? '',
    after: row.after?.original_text ?? '',
  };
  return (
    <li className={row.state}>
      <div>
        <strong>
          {row.code} · {labels[row.state]}
        </strong>
        <Side item={row.before} run={left} previous change={change} />
      </div>
      <div>
        <strong>Второй анализ</strong>
        <Side item={row.after} run={right} previous={false} change={change} />
      </div>
    </li>
  );
}

function Side({
  item,
  run,
  previous,
  change,
}: {
  item: Requirement | undefined;
  run: string;
  previous: boolean;
  change: TextChange;
}) {
  if (!item) return <p>Совпадения по документу и коду нет.</p>;
  return (
    <>
      <p className="notice">{categories[item.category]}</p>
      <p>
        {change.before && change.after ? (
          <Words change={change} previous={previous} />
        ) : (
          item.original_text
        )}
      </p>
      {item.sources.map(
        (source, i) =>
          source.version_id &&
          source.status === 'verified' && (
            <p key={i}>
              <CitationLink
                source={source}
                versionId={source.version_id}
                selection={{ id: item.id, label: item.original_text }}
                runId={run}
              >
                Сверить с <SourceGroupLabel source={source} />
              </CitationLink>
            </p>
          ),
      )}
    </>
  );
}
