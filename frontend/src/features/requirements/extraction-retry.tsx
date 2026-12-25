import { ApiError } from '../../shared/api/errors/api-error';
import {
  extractionRetryReason,
  type ExtractionRetryAvailability,
} from '../../shared/api/resources/extraction-retry';
import type { ExtractionSummary } from '../../shared/api/resources/extractions';
import { errorText } from '../../shared/api/transport/resource-client';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { Button } from '../../shared/ui/button';
import { useExtractionRetry } from './use-extraction-retry';
import { EvidenceRecovery } from './evidence-recovery';

type RetryState = ReturnType<typeof useExtractionRetry>;
type RetryProps = { run: ExtractionSummary | undefined; runId: string };
type RetryReason = NonNullable<ExtractionRetryAvailability['reason']>;
const reasons: Record<RetryReason, string> = {
  status_not_retryable: 'Текущее состояние анализа не допускает повтор. Обновите его состояние.',
  error_not_retryable:
    'Этот запуск не поддерживает повтор. Сохранённый результат доступен для проверки; новый анализ запускается отдельно.',
  attempt_limit: 'Использованы оба разрешённых повтора. Продолжить этот анализ нельзя.',
  request_budget_exhausted:
    'Общий бюджет запросов этого анализа исчерпан. Повтор не добавляет бюджет.',
  deadline_exhausted: 'Общий срок выполнения анализа исчерпан. Продолжение недоступно.',
  configuration_changed:
    'Профиль модели или настройки обработки изменились. Для новых настроек запустите новый анализ.',
  source_changed: 'Исходные версии документов изменились или недоступны. Продолжение не разрешено.',
  context_changed: 'План обработки источников изменился. Создайте новый анализ выбранных версий.',
  execution_active:
    'Предыдущая обработка ещё завершает сохранение. Обновите условия повтора через несколько секунд.',
  permission_denied: 'У вас нет права продолжать анализ в этой задаче.',
  source_correction_invalid:
    'Привязка не подтверждена. Обновите сведения об ошибке и выберите точный фрагмент той же редакции.',
};

export function ExtractionRetry({ run, runId }: RetryProps) {
  const scope = useTaskScope();
  return <RetryPanel key={`${scope.taskId}:${runId}`} run={run} runId={runId} />;
}

function RetryPanel({ run, runId }: RetryProps) {
  const status = run?.status;
  const state = useExtractionRetry(runId, status);
  if (status !== 'failed' && !state.pending && !state.mutation.data) return null;
  return (
    <section
      className="surface-card extraction-retry"
      aria-label="Продолжение незавершённого анализа"
    >
      <h2>Продолжение анализа</h2>
      {state.pending ? (
        <>
          <p className="notice evidence-warning" role="status">
            Исход команды повтора ещё не подтверждён. Проверка использует ту же команду для этого
            анализа и не создаёт новый повтор.
          </p>
          <Button disabled={state.mutation.isPending} onClick={() => state.submit()}>
            Проверить / повторить исходную команду
          </Button>
        </>
      ) : (
        status === 'failed' && <RetryAvailability state={state} runId={runId} />
      )}
      {state.mutation.isPending && <p role="status">Проверяем и сохраняем команду повтора…</p>}
      {state.mutation.isError && (
        <p className="notice error-text" role="alert">
          {retryFailure(state.mutation.error)}
        </p>
      )}
      {state.mutation.data && (
        <p className="notice" role="status">
          Команда повтора №{state.mutation.data.retry_number} принята. Следите за состоянием анализа
          выше.
        </p>
      )}
      <RetryTechnicalDetails state={state} runId={runId} />
    </section>
  );
}

function RetryAvailability({ state, runId }: { state: RetryState; runId: string }) {
  const { availability } = state;
  const value = availability.isError ? undefined : availability.data;
  return (
    <>
      {availability.isFetching && <p role="status">Проверяем возможность продолжения…</p>}
      {availability.isError && (
        <p className="notice error-text" role="alert">
          {apiFailure(
            availability.error,
            'Не удалось проверить возможность продолжения. Сервер не подтвердил допуск к повтору.',
          )}
        </p>
      )}
      {value && <RetryDecision state={state} value={value} runId={runId} />}
      <Button
        variant="ghost"
        disabled={availability.isFetching || state.mutation.isPending}
        onClick={state.refresh}
      >
        Обновить условия повтора
      </Button>
    </>
  );
}

function RetryDecision({
  state,
  value,
  runId,
}: {
  state: RetryState;
  value: ExtractionRetryAvailability;
  runId: string;
}) {
  const disabled =
    !value.eligible ||
    state.availability.isFetching ||
    state.mutation.isPending ||
    state.mutation.isError;
  return (
    <>
      {value.phase === 'clarifications' && (
        <p className="notice">
          Извлечение и нормализация завершены. Анализ остановлен на уточнениях: проверка оснований и
          формирование вопросов ещё не завершены. Кандидатов сохранено: {value.saved_requirements};
          с проверенными дословными цитатами: {value.verified_requirements}. Их смысл ещё требует
          проверки.
        </p>
      )}
      <p>
        Повторов использовано: {value.attempts_used} из {value.max_attempts}.
      </p>
      <p className="notice">{availabilityText(value)}</p>
      {value.failure && (
        <EvidenceRecovery
          key={value.failure.id}
          failure={value.failure}
          runId={runId}
          disabled={disabled}
          correct={state.submit}
        />
      )}
      {value.eligible && !state.mutation.isError && (
        <Button disabled={disabled} onClick={() => state.submit()}>
          Продолжить анализ · повтор {value.attempts_used + 1} из {value.max_attempts}
        </Button>
      )}
    </>
  );
}

function availabilityText(value: ExtractionRetryAvailability): string {
  if (value.eligible && value.phase === 'clarifications')
    return 'Можно повторить неудачный шаг уточнений. Сохранённые части и ответы будут использованы без повторного извлечения. Общие ограничения запросов и времени сохраняются.';
  if (value.eligible)
    return 'Можно продолжить этот анализ с сохранённого прогресса. Общие ограничения запросов и времени сохраняются.';
  return value.reason ? reasons[value.reason] : 'Сервер не разрешил продолжение анализа.';
}

function RetryTechnicalDetails({ state, runId }: { state: RetryState; runId: string }) {
  const operationId = state.pending?.operation_id ?? state.mutation.data?.operation_id;
  const error = state.mutation.error ?? state.availability.error;
  return (
    <details className="notice extraction-technical">
      <summary>Технические сведения повтора</summary>
      <dl>
        <dt>Анализ</dt>
        <dd>
          <code>{runId}</code>
        </dd>
        {operationId && (
          <>
            <dt>Идентификатор команды</dt>
            <dd>
              <code>{operationId}</code>
            </dd>
          </>
        )}
        {state.pending && (
          <>
            <dt>Зафиксированное число запросов</dt>
            <dd>{state.pending.expected_requests}</dd>
          </>
        )}
        {error instanceof ApiError && (
          <>
            <dt>HTTP / код ошибки</dt>
            <dd>
              <code>
                {error.status} / {error.code ?? 'не указан'}
              </code>
            </dd>
          </>
        )}
      </dl>
    </details>
  );
}

function retryFailure(error: unknown): string {
  if (error instanceof ApiError)
    return apiFailure(
      error,
      'Исход команды не подтверждён. Проверьте доступ и повторите исходную команду.',
    );
  return 'Исход команды не подтверждён. Проверьте подключение и повторите исходную команду.';
}

function apiFailure(error: unknown, fallback: string): string {
  if (!(error instanceof ApiError)) return fallback;
  const code = error.code ?? '';
  const reason = extractionRetryReason(code);
  if (reason) return reasons[reason];
  if (code === 'expected_requests_changed')
    return 'Число запросов анализа изменилось после проверки. Обновите условия повтора.';
  return errorText(code, fallback);
}
