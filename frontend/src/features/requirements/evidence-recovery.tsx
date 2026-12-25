import { useState } from 'react';
import type {
  ExtractionRetryAvailability,
  SourceCorrection,
} from '../../shared/api/resources/extraction-retry';
import type { SourceRef } from '../../shared/api/resources/extractions';
import { locatorText } from '../../shared/api/resources/documents';
import { sourceLabel } from '../../shared/ui/content/display-text';
import { TaskLink as Link } from '../../shared/ui/navigation/task-link';
import { Button } from '../../shared/ui/button';

type Failure = NonNullable<ExtractionRetryAvailability['failure']>;
const failureTitles: Record<Failure['stage'], string> = {
  clarification_questions: 'Остановлено формирование уточнения',
  conflict_assessment: 'Остановлена оценка противоречия',
  source_review: 'Остановлена проверка оснований уточнения',
};
const failureReasons: Record<Failure['reason'], string> = {
  quote_not_in_context:
    'Цитата не подтверждена в указанном фрагменте. Проверка этого вывода ещё не завершена.',
  invalid_requirement_reference:
    'Уточнение ссылается на требование вне выбранного контекста. Повторите неудачный шаг.',
  invalid_evidence: 'Основание вывода не прошло проверку. Повторите неудачный шаг.',
};

export function EvidenceRecovery({
  failure,
  runId,
  disabled,
  correct,
}: {
  failure: Failure;
  runId: string;
  disabled: boolean;
  correct: (command: SourceCorrection) => void;
}) {
  const [fragmentId, setFragmentId] = useState('');
  const [reason, setReason] = useState('');
  const canBind =
    failure.stage === 'clarification_questions' && failure.reason === 'quote_not_in_context';
  return (
    <div className="notice evidence-warning evidence-recovery">
      <FailureDescription failure={failure} runId={runId} />
      {!canBind ? (
        <p>
          Для продолжения повторите неудачный шаг проверки. Сохранённые выводы остаются кандидатами.
        </p>
      ) : failure.matching_sources.length === 0 ? (
        <p>
          Дословная цитата не найдена в допустимых фрагментах этой редакции. Повторите неудачный
          шаг; ручной перенос сейчас недоступен.
        </p>
      ) : (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (!disabled && fragmentId && reason.trim())
              correct({
                failure_id: failure.id,
                fragment_id: fragmentId,
                reason: reason.trim(),
              });
          }}
        >
          <fieldset disabled={disabled}>
            <legend>Исправить место цитаты</legend>
            <p>
              Сервер нашёл тот же текст в этой редакции. Откройте источник и проверьте смысл перед
              сохранением.
            </p>
            <label className="field-label">
              Правильный фрагмент
              <select
                value={fragmentId}
                onChange={(event) => setFragmentId(event.target.value)}
                required
              >
                <option value="">Выберите фрагмент</option>
                {failure.matching_sources.map((source, index) => (
                  <option key={source.fragment_id} value={source.fragment_id}>
                    Фрагмент {index + 1}
                    {source.locator &&
                      source.locator.kind !== 'lines' &&
                      ` · ${sourceLabel(source)}`}
                  </option>
                ))}
              </select>
            </label>
            {failure.matching_sources
              .filter((source) => source.fragment_id === fragmentId)
              .map((source) => (
                <RecoverySource
                  key={source.fragment_id}
                  source={source}
                  runId={runId}
                  label="Проверить выбранный источник"
                />
              ))}
            <label className="field-label">
              Причина исправления
              <textarea
                value={reason}
                onChange={(event) => setReason(event.target.value)}
                required
                maxLength={1000}
              />
            </label>
            <p>
              Поправка сохранит автора и историю. Она подтверждает место цитаты; требования остаются
              кандидатами для проверки.
            </p>
            <Button type="submit" disabled={disabled || !fragmentId || !reason.trim()}>
              Сохранить привязку и продолжить
            </Button>
          </fieldset>
        </form>
      )}
    </div>
  );
}

function FailureDescription({ failure, runId }: { failure: Failure; runId: string }) {
  return (
    <>
      <h3>{failureTitles[failure.stage]}</h3>
      <p>{failureReasons[failure.reason]}</p>
      {failure.source.quote && <pre className="source-original">{failure.source.quote}</pre>}
      {failure.source.version_id && (
        <RecoverySource source={failure.source} runId={runId} label="Открыть проблемный фрагмент" />
      )}
    </>
  );
}

function RecoverySource({
  source,
  runId,
  label,
}: {
  source: SourceRef;
  runId: string;
  label: string;
}) {
  if (!source.version_id || !source.locator) return <p>Исходный фрагмент недоступен.</p>;
  return (
    <>
      <Link
        className="text-link"
        to={`/documents?version=${encodeURIComponent(source.version_id)}&fragment=${encodeURIComponent(source.fragment_id)}&run=${encodeURIComponent(runId)}`}
      >
        {label}
      </Link>
      <details>
        <summary>Место в документе</summary>
        <p>{locatorText(source.locator)}</p>
      </details>
    </>
  );
}
