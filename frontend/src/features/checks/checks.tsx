import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useSearchParams } from 'react-router';
import { useChecks, latestChecks, labels, summary } from '../../shared/api/queries/checks';
import { taskKeys } from '../../shared/api/queries/query-keys';
import { repositoryDraft } from '../../shared/api/resources/repository';
import {
  runCheck,
  checkSchema,
  type CheckCommand,
  type Journal,
  type Report,
} from '../../shared/api/resources/checks';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { useCommandMutation } from '../../shared/hooks/use-command-mutation';
import { commandOutcomeUnknown } from '../../shared/api/errors/command-errors';
import { Button } from '../../shared/ui/button';
import { QueryError } from '../../shared/ui/feedback/query-error';
import { displayText } from '../../shared/ui/content/display-text';
import { CheckForm } from './check-form';
import { ReportCard } from './report';
import './styles.css';

export function Checks() {
  const query = useChecks();
  return (
    <div className="workspace-content check-page">
      <h1 tabIndex={-1}>Проверки архитектуры</h1>
      <p>
        Здесь можно сравнить срок готовности данных с требованием или вручную подтвердить чтение
        данных на схеме. Для оценки производительности нужен отдельный замер.
      </p>
      {query.isPending && <p role="status">Загружаем журнал…</p>}
      {query.isError && <QueryError error={query.error} retry={() => void query.refetch()} />}
      {query.isSuccess && <JournalPage journal={query.data} />}
    </div>
  );
}

function useDraft(version: number | null) {
  const { taskId, key } = useTaskScope();
  return useQuery({
    queryKey: [...key, 'check-draft', version],
    queryFn: () => repositoryDraft(taskId, Number(version)),
    enabled: !!version,
    staleTime: Infinity,
  });
}

function JournalPage({ journal }: { journal: Journal }) {
  const [params, select] = useSearchParams();
  const requested = params.get('record');
  const latest = latestChecks(journal);
  const entry = selectedRecord(journal, requested, latest);
  return (
    <>
      <div className="check-heading">
        <h2>
          {journal.version && 'Черновик №' + journal.version + ' · '}
          {summary(journal)}
        </h2>
        <span>
          Проверок срока · {latest.length} · Открытых рисков · {journal.risks.length}
        </span>
      </div>
      {params.has('version') && Number(params.get('version')) !== journal.version && (
        <p role="alert">Редакция сменилась. Сверьте историю проверок.</p>
      )}
      {journal.issues.map((issue, i) => (
        <p key={i} role="alert">
          Структура блокирует проверку и публикацию · {issue.field} · {issue.message}
        </p>
      ))}
      <div className="check-columns">
        <div className="check-stack">
          <Selected journal={journal} entry={entry} requested={requested} />
          <History
            journal={journal}
            pick={(record) => {
              select({ record });
              document.querySelector<HTMLElement>('.check-page h1')?.focus();
            }}
          />
          {journal.risks.length > 0 && (
            <section className="surface-card">
              <h2>Открытые риски</h2>
              {journal.risks.map((r, i) => (
                <p key={i}>{displayText(r)}</p>
              ))}
              <p>
                Без замера нельзя подтвердить время ответа. Принятое допущение, ответ ИИ и
                отсутствие вопросов не заменяют измерений.
              </p>
            </section>
          )}
        </div>
        <RunPanel journal={journal} />
      </div>
    </>
  );
}

function History({ journal, pick }: { journal: Journal; pick: (id: string) => void }) {
  const [filter, set] = useState('');
  const entries = journal.history.filter((r) => !filter || (r.outcome ?? 'human') === filter);
  return (
    <section className="surface-card">
      <div className="check-heading">
        <h2>История проверок</h2>
        <select aria-label="Исход проверки" value={filter} onChange={(e) => set(e.target.value)}>
          <option value="">Все записи</option>
          {Object.entries(labels).map(([key, value]) => (
            <option value={key} key={key}>
              {value}
            </option>
          ))}
          <option value="human">Ручные подтверждения</option>
        </select>
      </div>
      {!entries.length && <p>Нет записей</p>}
      {entries.map((r) => (
        <Row
          key={r.command.operation_id}
          entry={r}
          current={journal.current_ids.includes(r.command.operation_id)}
          pick={pick}
        />
      ))}
    </section>
  );
}

function Row({
  entry: r,
  current,
  pick,
}: {
  entry: Report;
  current: boolean;
  pick: (id: string) => void;
}) {
  return (
    <button className="check-row" onClick={() => pick(r.command.operation_id)}>
      <strong>
        №{r.command.draft.version} ·{' '}
        {r.outcome ? labels[r.outcome] : 'Частично подтверждено человеком'}
      </strong>
      <span>
        {r.flow} · {new Date(r.created_at).toLocaleString('ru-RU')}
      </span>
      <span>{current ? 'Актуально' : 'Устарело'}</span>
    </button>
  );
}

function RunPanel({ journal }: { journal: Journal }) {
  const [, select] = useSearchParams();
  const draft = useDraft(journal.draft?.version ?? null);
  const previous = journal.history.find((r) => r.command.declaration.kind === 'deadline');
  const { taskId, key } = useTaskScope();
  const client = useQueryClient();
  const { mutation, pending } = useCommandMutation({
    key: 'pending-check:' + taskId,
    schema: checkSchema,
    execute: runCheck,
    outcomeUnknown: commandOutcomeUnknown,
    onSuccess: async (receipt) => {
      await client.invalidateQueries({ queryKey: taskKeys(key).checks() });
      select({ record: receipt.command.operation_id });
    },
  });
  const send = (declaration: CheckCommand['declaration']) => {
    if (journal.draft)
      mutation.mutate({
        operation_id: crypto.randomUUID(),
        task_id: taskId,
        draft: journal.draft,
        declaration,
      });
  };
  return (
    <div className="check-stack">
      {mutation.isError && (
        <p role="alert">Запись не подтверждена. Сверьте редакцию, связь и доступность цитаты.</p>
      )}
      {pending && (
        <Button disabled={mutation.isPending} onClick={() => mutation.mutate(pending)}>
          Повторить команду
        </Button>
      )}
      {draft.isError && <p role="alert">Не удалось открыть модель этой редакции.</p>}
      {draft.data?.model && (
        <CheckForm
          key={draft.data.version}
          model={draft.data.model}
          previous={previous}
          send={send}
          busy={mutation.isPending || !!pending}
        />
      )}
    </div>
  );
}

function selectedRecord(journal: Journal, requested: string | null, latest: Report[]) {
  const entry = requested
    ? journal.history.find((r) => r.command.operation_id === requested)
    : (latest.find((r) => r.outcome === 'violation') ?? latest[0]);
  return entry;
}

function Selected({
  entry,
  journal,
  requested,
}: {
  entry: Report | undefined;
  journal: Journal;
  requested: string | null;
}) {
  const selected = useDraft(entry?.command.draft.version ?? null);
  const current = entry && journal.current_ids.includes(entry.command.operation_id);
  return (
    <>
      {' '}
      {selected.isError && <p role="alert">Модель исходной редакции недоступна.</p>}
      {entry ? (
        <ReportCard entry={entry} current={!!current} model={selected.data?.model ?? null} />
      ) : (
        <p className="surface-card">
          {requested
            ? 'Запись недоступна.'
            : 'Нет результата для текущего черновика. Выберите требование, цитату и поток.'}
        </p>
      )}
    </>
  );
}
