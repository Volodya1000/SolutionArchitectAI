import { ArrowLeft, Clock3, Layers3 } from 'lucide-react';
import { useState } from 'react';
import { ApiError } from '../../shared/api/errors/api-error';
import type { MemoryEntry } from '../../shared/api/resources/decision-memory';
import { Button } from '../../shared/ui/button';
import { ReadableContent } from '../../shared/ui/content/readable-content';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { DecisionCard } from './decision-card';
import { decisionDisplay } from './decision-display';
import { memoryAddress } from './memory-address';
import { useMemoryState } from './memory-state';
import { DecisionMeta } from './status';
import { DecisionSources } from './decision-sources';
import { useDecisionBasis, type DecisionBasis } from './use-decision-basis';

export function DecisionMemoryPage() {
  const state = useMemoryState();
  const query = state.decisionId ? state.detail : state.index;
  return (
    <section className="workspace-content memory-page" aria-labelledby="memory-title">
      <div className="memory-heading">
        <div>
          <h1 id="memory-title">
            {state.decisionId ? 'Основание решения' : 'Решения и основания'}
          </h1>
        </div>
        {state.history.data?.drafts.length || state.version ? (
          <MemoryRevision state={state} />
        ) : null}
      </div>
      <nav className="memory-navigation" aria-label="Переходы памяти задачи">
        {state.chatId && (
          <TaskLink to={`/chats/${state.chatId}`}>
            <ArrowLeft size={16} aria-hidden="true" /> Вернуться к обсуждению
          </TaskLink>
        )}
        {state.decisionId && (
          <TaskLink to={memoryAddress(undefined, state.version, state.chatId)}>
            <Layers3 size={16} aria-hidden="true" /> Все решения
          </TaskLink>
        )}
      </nav>
      <MemoryNotice state={state} query={query} />
      <MemoryContent state={state} />
    </section>
  );
}

function MemoryContent({ state }: { state: ReturnType<typeof useMemoryState> }) {
  const snapshot = state.snapshot;
  const basis = useDecisionBasis(
    snapshot?.version ?? 0,
    snapshot ? ('entry' in snapshot ? [snapshot.entry] : snapshot.decisions) : [],
  );
  if (state.invalidVersion || !snapshot) return null;
  const props = { basis, version: snapshot.version, chatId: state.chatId };
  return (
    <>
      {basis.currentVersion && basis.currentVersion > snapshot.version && (
        <p className="memory-history-notice">
          Вы смотрите историю решений.{' '}
          <TaskLink to={memoryAddress(undefined, undefined, state.chatId)}>
            Открыть текущую редакцию №{basis.currentVersion}
          </TaskLink>
        </p>
      )}
      {'entry' in snapshot ? (
        <DecisionCard entry={snapshot.entry} {...props} />
      ) : (
        <DecisionRegister entries={snapshot.decisions} {...props} />
      )}
    </>
  );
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
      <div className="memory-warning" role="alert">
        <p>Не удалось открыть память задачи. Проверьте подключение и повторите.</p>
        <Button
          variant="outline"
          onClick={() => {
            void query.refetch();
          }}
        >
          Повторить
        </Button>
      </div>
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
      <h2>Принятых решений пока нет</h2>
      <p>
        Здесь можно будет проверить, почему выбрали то или иное решение и на какие требования оно
        опирается. Сначала подготовьте архитектуру и примите предложение в черновик.
      </p>
      <TaskLink to="/proposals">Перейти к проектированию</TaskLink>
    </div>
  );
}

function MemoryRevision({ state }: { state: ReturnType<typeof useMemoryState> }) {
  const drafts = state.history.data?.drafts.filter((draft) => draft.valid) ?? [];
  const version = state.snapshot?.version ?? state.version;
  return (
    <div className="memory-revision">
      <label htmlFor="memory-revision">
        <Clock3 size={15} aria-hidden="true" /> Редакция модели
      </label>
      <select
        id="memory-revision"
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
            Черновик №{draft.version}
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
    </div>
  );
}

function DecisionRegister({
  entries,
  basis,
  version,
  chatId,
}: {
  entries: MemoryEntry[];
  basis: DecisionBasis;
  version: number;
  chatId: string | undefined;
}) {
  const [search, setSearch] = useState('');
  const displayed = entries.map((entry) => ({ entry, display: decisionDisplay(entry) }));
  const filtered = displayed.filter(({ entry, display }) =>
    `${display.title} ${display.reason} ${entry.requirements.map((item) => item.code).join(' ')} ${display.requirements.map((item) => item.text).join(' ')}`
      .toLocaleLowerCase('ru')
      .includes(search.toLocaleLowerCase('ru')),
  );
  return (
    <section className="memory-panel" aria-labelledby="memory-register-title">
      <div className="memory-register-heading">
        <h2 id="memory-register-title">Решения</h2>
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
        {filtered.map(({ entry, display }) => (
          <li key={entry.decision.id}>
            <div className="memory-row-heading">
              <TaskLink to={memoryAddress(entry.decision.id, version, chatId)}>
                {display.title}
              </TaskLink>
              <span className="memory-code">
                {entry.requirements
                  .map((item) => item.code)
                  .filter(Boolean)
                  .join(' · ')}
              </span>
            </div>
            <ReadableContent
              className="memory-row-summary"
              text={
                display.reason ||
                display.requirements[0]?.text ||
                display.alternative ||
                'Основание выбора не записано.'
              }
              showCode={false}
            />
            <DecisionSources entry={entry} basis={basis} compact />
            <div className="memory-row-footer">
              <DecisionMeta entry={entry} />
              <TaskLink to={memoryAddress(entry.decision.id, version, chatId)}>
                Открыть обоснование
              </TaskLink>
            </div>
            {!entry.origin && (
              <span className="memory-history-note">Исходное сообщение не связано</span>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
