import { useQuery } from '@tanstack/react-query';
import { GitBranch, RefreshCw } from 'lucide-react';
import { useState } from 'react';
import { type RepositoryHistory } from '../../shared/api/resources/repository';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { repositoryHistoryOptions } from '../../shared/api/queries/workspace-queries';
import { Button } from '../../shared/ui/button';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { PublicationHistory } from './history';
import { RepositoryPublication } from './publication';
import { DraftMetadata } from './publication-overview';
import { RepositorySnapshot, type SnapshotSelection } from './snapshot';

export function Repository() {
  const scope = useTaskScope();
  const history = useQuery({
    ...repositoryHistoryOptions(scope),
    retry: false,
    refetchInterval: (query) => (query.state.data?.status.pending_operations.length ? 1500 : false),
  });
  const [selection, setSelection] = useState<SnapshotSelection | null>(null);
  return (
    <section className="workspace-content repository-page" aria-labelledby="repository-title">
      <header className="repository-heading">
        <div>
          <h1 id="repository-title">Публикация и репозиторий</h1>
          <p>Рабочие редакции, история публикаций и неизменяемые снимки модели.</p>
          {history.data && (
            <TaskLink className="repository-jump" to="/repository#publication">
              К публикации
            </TaskLink>
          )}
        </div>
        <Button
          variant="ghost"
          disabled={history.isFetching}
          onClick={() => {
            void history.refetch();
          }}
        >
          <RefreshCw size={16} aria-hidden="true" />
          Обновить
        </Button>
      </header>
      {history.isPending && (
        <p role="status" className="repository-panel">
          Загружаем редакции и проверяем состояние веток…
        </p>
      )}
      {history.isError && (
        <div role="alert" className="repository-panel repository-warning">
          Не удалось прочитать репозиторий. Проверьте подключение и обновите состояние. Публикация
          недоступна до проверки рабочей ветки.
        </div>
      )}
      {history.data && (
        <>
          <div className="repository-columns">
            <RepositoryPublication history={history.data} />
            <section className="repository-panel" aria-labelledby="draft-history-title">
              <h2 id="draft-history-title">Рабочие редакции</h2>
              <p className="repository-description">
                Любую рабочую редакцию можно открыть и выбрать для публикации.
              </p>
              {history.data.drafts.length === 0 && (
                <div className="repository-empty">
                  <h3>Нужна рабочая редакция</h3>
                  <p>
                    Примите анализ требований или архитектурное предложение, затем вернитесь к
                    публикации.
                  </p>
                  <TaskLink to="/requirements">К требованиям</TaskLink>
                </div>
              )}
              <ul className="repository-draft-list">
                {history.data.drafts.map((draft) => (
                  <li key={draft.version}>
                    <div>
                      <Button
                        variant="ghost"
                        onClick={() => setSelection({ kind: 'draft', version: draft.version })}
                      >
                        Черновик №{draft.version}
                      </Button>
                      <span>
                        {draft.version === history.data.status.draft_version
                          ? 'Текущий'
                          : 'Предыдущий'}
                        {draft.version === history.data.status.published_draft_version &&
                          ' · опубликован'}
                        {!draft.valid && ' · требует исправления'}
                      </span>
                      <DraftMetadata history={history.data} draft={draft} />
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          </div>
          <RepositoryBranches history={history.data} select={setSelection} />
          <PublicationHistory history={history.data} select={setSelection} />
          {selection && (
            <RepositorySnapshot key={JSON.stringify(selection)} selection={selection} />
          )}
        </>
      )}
    </section>
  );
}

function RepositoryBranches({
  history,
  select,
}: {
  history: RepositoryHistory;
  select: (value: SnapshotSelection) => void;
}) {
  const { status, observed_main_head: main } = history;
  const { binding } = status;
  const diverged = binding.head_sha !== status.observed_head;
  return (
    <section className="repository-panel" aria-labelledby="repository-branches-title">
      <h2 id="repository-branches-title">
        <GitBranch size={18} aria-hidden="true" />
        Редакции задачи
      </h2>
      <details>
        <summary>Ветки и состояние Git</summary>
        <div className="repository-branches">
          <div>
            <h3>Рабочая ветка</h3>
            <code>{branchName(binding.branch_ref)}</code>
            <p>Обновляется при явной публикации рабочей редакции.</p>
            <WorkingBranchHeads
              diverged={diverged}
              saved={binding.head_sha}
              observed={status.observed_head}
            />
            {status.published_head && (
              <Button
                variant="ghost"
                onClick={() => select({ kind: 'git', sha: status.published_head ?? '' })}
              >
                Открыть опубликованный снимок
              </Button>
            )}
          </div>
          <div>
            <h3>Основная ветка · main</h3>
            <p>Публикация в ветку задачи сохраняет main. Слияние — отдельный этап.</p>
            <dl>
              <dt>Наблюдаемый main</dt>
              <dd>
                <code>{main ?? 'Не задан'}</code>
              </dd>
              <dt>База этой задачи</dt>
              <dd>
                <code>{binding.base_main_sha ?? 'Не закреплена'}</code>
              </dd>
            </dl>
            {binding.base_main_sha && (
              <Button
                variant="ghost"
                onClick={() => select({ kind: 'git', sha: binding.base_main_sha ?? '' })}
              >
                Открыть закреплённую базу main
              </Button>
            )}
          </div>
        </div>
      </details>
      {main && main !== binding.base_main_sha && (
        <p className="repository-warning">
          Основная ветка изменилась после создания задачи. Для просмотра доступна закреплённая база;
          новую редакцию нужно рассмотреть отдельно.
        </p>
      )}
      <RepositoryDivergence diverged={diverged} state={binding.git_state} />
    </section>
  );
}

function RepositoryDivergence({
  diverged,
  state,
}: {
  diverged: boolean;
  state: RepositoryHistory['status']['binding']['git_state'];
}) {
  if (!diverged && state !== 'reconciliation_required') return null;
  return (
    <div role="alert" className="repository-warning">
      <strong>Требуется сверка Git и журнала</strong>
      <p>
        {diverged
          ? 'Последний коммит рабочей ветки отличается от сохранённого в базе данных.'
          : 'Журнал операции требует сверки состояния Git.'}{' '}
        Новая публикация заблокирована. Откройте сведения об операции ниже и сопоставьте коммиты с
        журналом. Восстановите разрешённую базу с администратором репозитория и обновите состояние.
      </p>
    </div>
  );
}

function branchName(ref: string | null) {
  return ref ? ref.replace('refs/heads/', '') : 'Ещё не создана';
}

function WorkingBranchHeads({
  diverged,
  saved,
  observed,
}: {
  diverged: boolean;
  saved: string | null;
  observed: string | null;
}) {
  return (
    <dl>
      <dt>{diverged ? 'Сохранённый HEAD' : 'HEAD рабочей ветки'}</dt>
      <dd>
        <code>{saved ?? 'Не задан'}</code>
      </dd>
      {diverged && (
        <>
          <dt>Наблюдаемый HEAD</dt>
          <dd>
            <code>{observed ?? 'Не задан'}</code>
          </dd>
        </>
      )}
    </dl>
  );
}
