import { ArrowLeft, Clock3, Layers3 } from 'lucide-react';
import { useState } from 'react';
import type { MemoryEntry } from '../../shared/api/decision-memory';
import { TaskLink } from '../../shared/ui/task-link';
import { Button } from '../../shared/ui/button';
import { QueryError } from '../../shared/ui/query-error';
import { DecisionCard } from './decision-card';
import { DecisionStatus } from './status';
import { memoryAddress } from './memory-address';
import { useMemoryState } from './memory-state';
import { ApiError } from '../../shared/api/api-error';
import './styles.css';

export function DecisionMemoryPage() {
  const state = useMemoryState();
  const query = state.decisionId ? state.detail : state.index;
  const snapshot = state.invalidVersion ? undefined : state.snapshot;
  return (
    <section className="workspace-content memory-page" aria-labelledby="memory-title">
      <div className="memory-heading">
        <div>
          <h1 id="memory-title">{state.decisionId ? 'Основание решения' : 'Память задачи'}</h1>
          <p>Принятый выбор, гипотезы и история оснований в выбранной редакции.</p>
        </div>
        <MemoryRevision state={state} />
      </div>
      <nav className="memory-navigation" aria-label="Переходы памяти задачи">
        {state.chatId && (
          <TaskLink to={`/chats/${state.chatId}`}>
            <ArrowLeft size={16} aria-hidden="true" /> Вернуться к обсуждению
          </TaskLink>
        )}
        {state.decisionId && (
          <TaskLink to={memoryAddress(undefined, state.version, state.chatId)}>
            <Layers3 size={16} aria-hidden="true" /> Все решения этой редакции
          </TaskLink>
        )}
      </nav>
      <MemoryNotice state={state} query={query} />
      <MemoryContent state={state} />
      {snapshot && (
        <details className="memory-technical">
          <summary>Технические сведения редакции</summary>
          <p>Черновик №{snapshot.version}</p>
          <p>SHA-256 модели: {snapshot.model_digest}</p>
        </details>
      )}
    </section>
  );
}

function MemoryContent({ state }: { state: ReturnType<typeof useMemoryState> }) {
  if (state.invalidVersion || !state.snapshot) return null;
  if (state.decisionId)
    return state.detail.data ? (
      <DecisionCard
        entry={state.detail.data.entry}
        version={state.detail.data.version}
        chatId={state.chatId}
      />
    ) : null;
  return state.index.data ? (
    <DecisionRegister
      entries={state.index.data.decisions}
      version={state.index.data.version}
      chatId={state.chatId}
    />
  ) : null;
}

function MemoryNotice({
  state,
  query,
}: {
  state: ReturnType<typeof useMemoryState>;
  query: ReturnType<typeof useMemoryState>['index'] | ReturnType<typeof useMemoryState>['detail'];
}) {
  if (state.invalidVersion)
    return <p role="alert">Некорректная редакция в ссылке. Выберите доступный черновик.</p>;
  if (query.isPending || state.latestPending)
    return <p role="status">Открываем память выбранной редакции…</p>;
  if (query.error instanceof ApiError && query.error.status === 404)
    return <UnavailableMemory state={state} />;
  if (query.isError)
    return (
      <QueryError
        error={query.error}
        retry={() => {
          void query.refetch();
        }}
      />
    );
  return null;
}

function UnavailableMemory({ state }: { state: ReturnType<typeof useMemoryState> }) {
  if (state.decisionId || state.version !== undefined)
    return (
      <div className="memory-panel">
        <h2>Решение или редакция недоступны</h2>
        <p>
          В выбранном черновике №{state.version ?? 'текущем'} это решение не найдено или недоступно.
          Исторические сведения не заменяются текущими.
        </p>
        <TaskLink to="/decisions">Открыть память текущей редакции</TaskLink>
      </div>
    );
  return (
    <div className="memory-panel memory-empty">
      <Layers3 size={28} aria-hidden="true" />
      <h2>Модель ещё не подготовлена</h2>
      <p>
        Импортируйте принятый анализ и примите предложение в черновик. Тогда здесь появятся решения
        и их основания.
      </p>
      <TaskLink to="/proposals">Открыть предложения</TaskLink>
    </div>
  );
}

function MemoryRevision({ state }: { state: ReturnType<typeof useMemoryState> }) {
  const drafts = state.history.data?.drafts.filter((draft) => draft.valid) ?? [];
  const version = state.snapshot?.version ?? state.version;
  return (
    <label className="memory-revision">
      <span>
        <Clock3 size={15} aria-hidden="true" /> Редакция модели
      </span>
      <select
        aria-label="Редакция модели"
        value={version ?? ''}
        onChange={(event) => state.selectVersion(event.target.value)}
        disabled={drafts.length === 0}
      >
        {version === undefined && <option value="">Текущий черновик</option>}
        {version !== undefined && !drafts.some((draft) => draft.version === version) && (
          <option value={version}>Черновик №{version}</option>
        )}
        {drafts.map((draft) => (
          <option key={draft.version} value={draft.version}>
            Черновик №{draft.version} · {new Date(draft.created_at).toLocaleDateString('ru-RU')}
          </option>
        ))}
      </select>
      {state.history.isError && (
        <span className="memory-muted">
          История редакций недоступна.{' '}
          <Button
            variant="ghost"
            onClick={() => {
              void state.history.refetch();
            }}
          >
            Повторить
          </Button>
        </span>
      )}
    </label>
  );
}

function DecisionRegister({
  entries,
  version,
  chatId,
}: {
  entries: MemoryEntry[];
  version: number;
  chatId: string | undefined;
}) {
  const [search, setSearch] = useState('');
  const filtered = entries.filter(({ display_title, rationale }) =>
    `${display_title} ${rationale}`
      .toLocaleLowerCase('ru')
      .includes(search.toLocaleLowerCase('ru')),
  );
  return (
    <section className="memory-panel" aria-labelledby="memory-register-title">
      <div className="memory-register-heading">
        <h2 id="memory-register-title">Решения · Черновик №{version}</h2>
        <label className="sr-only" htmlFor="memory-search">
          Поиск решений
        </label>
        <input
          id="memory-search"
          type="search"
          placeholder="Найти решение или основание"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
      </div>
      {entries.length === 0 && (
        <div className="memory-empty">
          <Layers3 size={28} aria-hidden="true" />
          <h3>Решений в этой редакции пока нет</h3>
          <p>После принятия предложения здесь появится выбор архитектора и его основание.</p>
          <TaskLink to="/proposals">Открыть предложения</TaskLink>
        </div>
      )}
      {entries.length > 0 && filtered.length === 0 && <p>По этому запросу решений не найдено.</p>}
      <ul className="memory-register">
        {filtered.map((entry) => (
          <li key={entry.decision.id}>
            <div className="memory-row-heading">
              <TaskLink to={memoryAddress(entry.decision.id, version, chatId)}>
                {entry.display_title}
              </TaskLink>
              <DecisionStatus entry={entry} />
            </div>
            <p>{entry.rationale || 'Основание выбора не записано.'}</p>
            <span className="memory-muted">
              Редакция решения {entry.decision.revision} ·{' '}
              {entry.origin?.actor_name ?? entry.decision.provenance.author}
            </span>
            {!entry.origin && (
              <span className="memory-history-note">Исходное сообщение не связано</span>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
