import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useSearchParams } from 'react-router';
import {
  useChecks,
  flowLabel,
  latestChecks,
  measurementEnvironment,
  labels,
  priorityCheck,
  resultLabel,
  summary,
} from '../../shared/api/queries/checks';
import { ApiError } from '../../shared/api/errors/api-error';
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
import { CheckForm, type CheckActions } from './check-form';
import { ReportCard } from './report';
import './styles.css';

export function Checks() {
  const query = useChecks();
  return (
    <div className="workspace-content check-page">
      <h1 tabIndex={-1}>Проверки архитектуры</h1>
      <p>
        Сравните срок готовности данных, загрузите замер времени ответа или вручную подтвердите
        чтение данных на схеме.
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
  const entry = selectedRecord(journal, requested);
  const { actions, mutation, pending } = useRunCheck(journal);
  return (
    <>
      <JournalHeading journal={journal} entry={entry} />
      {params.has('version') && Number(params.get('version')) !== journal.version && (
        <p role="alert">Редакция сменилась. Сверьте историю проверок.</p>
      )}
      {journal.issues.map((issue, i) => (
        <p key={i} role="alert">
          Структура блокирует проверку и публикацию · {issue.field} · {issue.message}
        </p>
      ))}
      {mutation.isError && <p role="alert">{checkFailure(mutation.error)}</p>}
      {pending && (
        <Button disabled={mutation.isPending} onClick={() => mutation.mutate(pending)}>
          Повторить команду
        </Button>
      )}
      <div className="check-columns">
        <div className="check-stack">
          <Selected journal={journal} entry={entry} requested={requested} {...actions} />
          <CheckHistory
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
        <RunPanel journal={journal} selected={entry} {...actions} />
      </div>
    </>
  );
}

function JournalHeading({ journal, entry }: { journal: Journal; entry: Report | undefined }) {
  const timeouts = latestChecks(journal, 'timeout');
  const plans = timeouts.filter((row) => !measurementEnvironment(row.command.declaration)).length;
  const status = summary(journal);
  const version = journal.version ? 'Черновик №' + journal.version : '';
  return (
    <div className="check-heading">
      <h2>
        {version}
        {(!entry || status !== resultLabel(entry)) && (version ? ' · ' + status : status)}
      </h2>
      <span>
        Проверок срока · {latestChecks(journal).length} · Замеров · {timeouts.length - plans}
        {plans > 0 && ' · Планов без замера · ' + plans} · Открытых рисков · {journal.risks.length}
      </span>
    </div>
  );
}

export function CheckHistory({ journal, pick }: { journal: Journal; pick: (id: string) => void }) {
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
  const plan = r.command.declaration.kind === 'timeout' && r.timeout_plan;
  return (
    <button className="check-row" onClick={() => pick(r.command.operation_id)}>
      <strong>
        №{r.command.draft.version} · {resultLabel(r)}
      </strong>
      {plan && (
        <span>
          Вызов · {plan.caller} → {plan.receiver} · тайм-аут {plan.limit_ms} мс
        </span>
      )}
      <span>{flowLabel(r)}</span>
      <span>
        {current ? 'Актуально' : 'Устарело'} · {new Date(r.created_at).toLocaleString('ru-RU')}
      </span>
    </button>
  );
}

function useRunCheck(journal: Journal) {
  const [, select] = useSearchParams();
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
    onError: async (error) => {
      if (error instanceof ApiError && error.status === 409) {
        await client.invalidateQueries({ queryKey: taskKeys(key).checks() });
      }
    },
  });
  const send = (declaration: CheckCommand['declaration']) => {
    if (journal.draft)
      mutation.mutate({
        operation_id:
          (declaration.kind === 'timeout' && declaration.measurement?.run_id) ||
          crypto.randomUUID(),
        task_id: taskId,
        draft: journal.draft,
        declaration,
      });
  };
  return { actions: { send, busy: mutation.isPending || !!pending }, mutation, pending };
}

function checkFailure(error: Error) {
  const reasons: Record<string, string> = {
    check_timeout_required:
      'Для тайм-аута выберите «Измерить тайм-аут вызова». Срок готовности измеряет время суток.',
    check_call_missing: 'Выберите поток с вызовом между теми же участниками.',
    check_timeout_ambiguous:
      'Сверьте направление вызова с цитатой. Нужен один тайм-аут в секундах или миллисекундах. Если вызовов несколько, цитата должна указывать на конкретный вызов.',
    check_timeout_too_long:
      'Выберите цитату до 4096 символов. Имя каждого участника должно быть не длиннее 512 символов.',
    check_source_changed:
      'Загружена новая версия BRD. Обновите архитектуру и подготовьте новый план замера.',
    check_timeout_changed:
      'Документ, поток или условия вызова изменились. Подготовьте новый план замера.',
    check_measurement_invalid: 'Проверьте дату и идентификатор замера.',
    draft_version_conflict: 'Черновик изменился. Сверьте требование и поток в новой редакции.',
    operation_conflict:
      'Идентификатор уже использован. Для нового замера нужен новый файл результата.',
  };
  const reason = error instanceof ApiError && error.code ? reasons[error.code] : undefined;
  return reason ?? 'Запись не подтверждена. Сверьте редакцию, связь и доступность цитаты.';
}

function RunPanel({
  journal,
  selected,
  ...actions
}: CheckActions & { journal: Journal; selected: Report | undefined }) {
  const draft = useDraft(journal.draft?.version ?? null);
  const previous =
    selected?.command.declaration.kind === 'timeout' &&
    journal.current_ids.includes(selected.command.operation_id)
      ? selected
      : journal.history.find((r) => r.command.declaration.kind === 'deadline');
  return (
    <div className="check-stack">
      {draft.isError && <p role="alert">Не удалось открыть модель этой редакции.</p>}
      {draft.data?.model && (
        <CheckForm
          key={draft.data.version}
          model={draft.data.model}
          previous={previous}
          {...actions}
        />
      )}
    </div>
  );
}

function selectedRecord(journal: Journal, requested: string | null) {
  const entry = requested
    ? journal.history.find((r) => r.command.operation_id === requested)
    : priorityCheck(journal);
  return entry;
}

function Selected({
  entry,
  journal,
  requested,
  ...actions
}: CheckActions & {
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
        <ReportCard
          entry={entry}
          current={!!current}
          model={selected.data?.model ?? null}
          {...actions}
        />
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
