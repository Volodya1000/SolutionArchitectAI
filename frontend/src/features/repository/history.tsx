import { History } from 'lucide-react';
import type { RepositoryHistory } from '../../shared/api/resources/repository';
import { publicationFailure, publicationReceipt } from '../../shared/api/resources/publications';
import { Button } from '../../shared/ui/button';
import { ReadableContent } from '../../shared/ui/content/readable-content';
import type { SnapshotSelection } from './snapshot';

const outcomes = {
  pending: 'Выполняется',
  succeeded: 'Опубликовано',
  conflict: 'Конфликт',
  rejected: 'Отклонено',
};
export function PublicationHistory({
  history,
  select,
}: {
  history: RepositoryHistory;
  select: (value: SnapshotSelection) => void;
}) {
  return (
    <section className="repository-panel" aria-labelledby="publication-history-title">
      <h2 id="publication-history-title">
        <History size={18} aria-hidden="true" />
        История публикаций
      </h2>
      {history.publications.length === 0 && (
        <div className="repository-empty">
          <h3>Публикаций пока нет</h3>
          <p>
            После явной публикации здесь появятся причина, результат операции и доступный снимок
            Git.
          </p>
        </div>
      )}
      <ol className="repository-history">
        {history.publications.map((entry) => {
          const operation = entry.operation;
          const receipt = publicationReceipt(operation);
          return (
            <li key={operation.operation_id}>
              <div className="repository-history-heading">
                <h3>Черновик №{operation.draft_version}</h3>
                <span className={`repository-status repository-status-${operation.outcome}`}>
                  {outcomes[operation.outcome]}
                </span>
              </div>
              <ReadableContent className="repository-reason" text={entry.reason} />
              <p className="repository-description">
                {entry.author_name} ·{' '}
                <time dateTime={entry.created_at}>
                  {new Date(entry.created_at).toLocaleString('ru-RU')}
                </time>
              </p>
              <details>
                <summary>Сведения об операции</summary>
                <dl>
                  <dt>Ожидаемый HEAD</dt>
                  <dd>
                    <code>{operation.expected_head}</code>
                  </dd>
                  <dt>Наблюдаемый HEAD операции</dt>
                  <dd>
                    <code>{entry.observed_head ?? 'Наблюдение не записано'}</code>
                  </dd>
                  <PublicationGitResult
                    confirmed={receipt?.commit_sha ?? null}
                    planned={operation.planned_sha}
                  />
                </dl>
                <dl>
                  <dt>Идентификатор</dt>
                  <dd>
                    <code>{operation.operation_id}</code>
                  </dd>
                  <dt>Стадия</dt>
                  <dd>{operation.stage}</dd>
                  <dt>Восстановление</dt>
                  <dd>{operation.recovery_status}</dd>
                </dl>
                {operation.error && (
                  <p>
                    Код ошибки: <code>{operation.error.code}</code>
                  </p>
                )}
                {operation.diagnostic && <p>Основание сверки: {operation.diagnostic}</p>}
              </details>
              {receipt && (
                <Button
                  variant="ghost"
                  onClick={() => select({ kind: 'git', sha: receipt.commit_sha })}
                >
                  Открыть снимок №{operation.draft_version}
                </Button>
              )}
              {operation.error && (
                <p role="alert" className="repository-warning">
                  {publicationFailure(operation.error.code)}
                </p>
              )}
              {operation.recovery_status === 'reconciliation_required' && (
                <p className="repository-warning">
                  Нужна сверка Git с журналом. Сопоставьте SHA операции и сохранённый HEAD; новая
                  публикация не заменяет эту операцию.
                </p>
              )}
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function PublicationGitResult({
  confirmed,
  planned,
}: {
  confirmed: string | null;
  planned: string | null;
}) {
  return (
    <>
      <dt>Подтверждённый commit</dt>
      <dd>
        <code>{confirmed ?? 'Commit не подтверждён'}</code>
      </dd>
      {!confirmed && planned && (
        <>
          <dt>Запланированный commit</dt>
          <dd>
            <code>{planned}</code>
          </dd>
        </>
      )}
    </>
  );
}
