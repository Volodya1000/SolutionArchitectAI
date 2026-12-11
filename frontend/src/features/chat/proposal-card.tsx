import { useEffect, useRef } from 'react';
import {
  proposalError,
  type ProposalProgress,
  type ProposalView,
} from '../../shared/api/proposals';
import { Button } from '../../shared/ui/button';
import {
  displayText,
  displayTitle,
  displaySegments,
  distinctDisplayTexts,
  parseCodedRow,
} from '../../shared/ui/display-text';
import { OriginalText, ReadableContent } from '../../shared/ui/readable-content';
import { ProposalClaims, ProposalEvidence } from './proposal-evidence';
import { ProposalActions } from './proposal-actions';
import { useProposalQueries } from './use-proposal-queries';
import { ProposalPublication } from './proposal-publication';
import { ProposalApplicability } from './proposal-applicability';
import { useSavedSketch } from './use-sketch-command';

const statuses: Readonly<Record<ProposalView['status'], string>> = {
  running: 'Готовим предложение…',
  ready: 'Готово к рассмотрению',
  needs_input: 'Нужно уточнение',
  invalid: 'Предложение не прошло проверку',
  failed: 'Не удалось подготовить предложение',
  cancelled: 'Предложение отменено',
  interrupted: 'Подготовка прервана',
  rejected: 'Отклонено',
  superseded: 'Заменено исправленным предложением',
  stale: 'База предложения изменилась',
  already_accounted: 'Изменение уже учтено',
  accepted: 'Принято в черновик',
};

export function ProposalCard({
  taskId,
  messageId,
  standalone = false,
}: {
  taskId: string;
  messageId: string;
  standalone?: boolean;
}) {
  const { progress, review, refresh } = useProposalQueries(taskId, messageId);
  const article = useRef<HTMLElement>(null);
  useEffect(() => {
    if (window.location.hash === `#proposal-${messageId}` && article.current) {
      article.current.scrollIntoView?.({ block: 'center' });
      article.current.focus();
    }
  }, [messageId, progress.isSuccess]);
  const proposal = review.isSuccess ? review.data : undefined;
  if (progress.isPending) return <p role="status">Открываем сохранённое предложение…</p>;
  return (
    <>
      {progress.isError && <div role="alert">{proposalError(progress.error)}</div>}
      {progress.isSuccess && (
        <article
          ref={article}
          tabIndex={-1}
          className="proposal-card"
          aria-label="Предложение изменения модели"
          id={`proposal-${progress.data.proposal_id}`}
        >
          <ProposalHeading
            proposal={proposal}
            progress={progress.data}
            standalone={standalone}
            taskId={taskId}
          />
          {review.isError && <div role="alert">{proposalError(review.error)}</div>}
          {proposal && <ProposalReview proposal={proposal} taskId={taskId} />}
          <ProposalActions progress={progress.data} proposal={proposal} taskId={taskId} />
        </article>
      )}
      <Button
        variant="ghost"
        disabled={progress.isFetching || review.isFetching}
        onClick={() => {
          void refresh();
        }}
      >
        Обновить предложение
      </Button>
    </>
  );
}

function ProposalHeading({
  proposal,
  progress,
  standalone,
  taskId,
}: {
  proposal: ProposalView | undefined;
  progress: ProposalProgress;
  standalone: boolean;
  taskId: string;
}) {
  return (
    <header className="proposal-heading">
      <h3>{proposal ? proposalTitle(proposal.request_text) : 'Предложение изменения'}</h3>
      <p>
        {standalone ? (
          <a href={`/tasks/${taskId}/chats/${progress.chat_id}#proposal-${progress.proposal_id}`}>
            Исходное обсуждение
          </a>
        ) : (
          <a href={`/tasks/${taskId}/proposals/${progress.proposal_id}`}>Открыть предложение</a>
        )}
      </p>
      <p className="proposal-status">
        <span role="status">{statuses[proposal?.status ?? progress.status]}</span>
        <small>
          {' '}
          · {proposal?.accepted_version ? `черновик №${proposal.accepted_version} · ` : ''}
          основание №{progress.base_version}
        </small>
      </p>
    </header>
  );
}

function ProposalReview({ proposal, taskId }: { proposal: ProposalView; taskId: string }) {
  return (
    <>
      <p className="proposal-author">
        Автор запроса: {proposal.author_name} ·{' '}
        <time dateTime={proposal.created_at}>
          {new Date(proposal.created_at).toLocaleString('ru-RU')}
        </time>
      </p>
      <details>
        <summary>Запрос архитектора</summary>
        <ReadableContent className="proposal-text" text={proposal.request_text} />
      </details>
      {proposal.parent_proposal_id && (
        <p>
          Исправляет{' '}
          <a href={`/tasks/${taskId}/proposals/${proposal.parent_proposal_id}`}>
            предыдущее предложение
          </a>
        </p>
      )}
      {proposal.feedback && (
        <>
          <h4>Что исправить</h4>
          <ReadableContent className="proposal-text" text={proposal.feedback} />
        </>
      )}
      {proposal.source_sketch_id && (
        <ProposalSketchSource taskId={taskId} sketchId={proposal.source_sketch_id} />
      )}
      <ProposalExplanation proposal={proposal} />
      <ProposalEvidence
        requirement={proposal.requirement}
        taskId={taskId}
        version={proposal.base_version}
        compact
      />
      <ProposalUncertainty proposal={proposal} />
      <ProposalClaims proposal={proposal} taskId={taskId} />
      <ProposalApplicability proposal={proposal} taskId={taskId} />
      <ProposalDiff proposal={proposal} />
      <ProposalStaleComparison proposal={proposal} />
      <ProposalCoverage proposal={proposal} />
      {proposal.diagnostics.length > 0 && (
        <section aria-label="Проверки и область покрытия">
          <h4>Проверки и область покрытия</h4>
          <ul>
            {proposal.diagnostics.map((diagnostic, index) => (
              <li key={index}>{displayText(diagnostic)}</li>
            ))}
          </ul>
        </section>
      )}
      {proposal.reason && (
        <>
          <h4>Причина решения</h4>
          <ReadableContent className="proposal-text" text={proposal.reason} />
        </>
      )}
      <ProposalDecisionAudit proposal={proposal} />
      <ProposalTechnical proposal={proposal} />
      <ProposalPublication proposal={proposal} taskId={taskId} />
    </>
  );
}

function ProposalSketchSource({ taskId, sketchId }: { taskId: string; sketchId: string }) {
  const sketch = useSavedSketch(taskId, sketchId);
  if (sketch.isPending) return <p role="status">Открываем исходный эскиз…</p>;
  if (sketch.isError)
    return (
      <p role="alert">
        Не удалось открыть исходный эскиз.{' '}
        <Button
          variant="ghost"
          onClick={() => {
            void sketch.refetch();
          }}
        >
          Повторить загрузку эскиза
        </Button>
      </p>
    );
  return (
    <p>
      <a href={`/tasks/${taskId}/chats/${sketch.data.chat_id}#message-${sketch.data.message_id}`}>
        Эскиз «{sketch.data.graph.title}» · вариант {sketch.data.version}
      </a>
    </p>
  );
}

function proposalTitle(request: string): string {
  const prefix = request.split(': ')[0]?.trim();
  if (prefix && prefix.length >= 12 && prefix.length <= 90) return prefix;
  const full = displayTitle(request, 'Предложение изменения', Infinity);
  if (full.length <= 90) return full;
  const clipped = full.slice(0, 90);
  const boundary = clipped.lastIndexOf(' ');
  return boundary > 0 ? `${clipped.slice(0, boundary)}…` : 'Предложение изменения';
}

function rationaleText(proposal: ProposalView): string | null {
  const row = parseCodedRow(proposal.requirement.text);
  if (!row || !proposal.rationale) return proposal.rationale;
  return displaySegments(proposal.rationale)
    .map((segment) =>
      segment.code ? segment.text : segment.text.replaceAll(proposal.requirement.text, row.text),
    )
    .join('');
}

function ProposalExplanation({ proposal }: { proposal: ProposalView }) {
  return (
    <>
      {proposal.rationale && (
        <>
          <h4>Обоснование</h4>
          <ReadableContent
            className="proposal-text"
            text={rationaleText(proposal) ?? proposal.rationale}
          />
        </>
      )}
      {proposal.alternative && (
        <>
          <h4>Альтернатива и последствия</h4>
          <ReadableContent className="proposal-text" text={proposal.alternative} />
        </>
      )}
      {proposal.question && (
        <>
          <h4>Вопрос архитектору</h4>
          <ReadableContent className="proposal-text" text={proposal.question} />
        </>
      )}
    </>
  );
}

function ProposalDiff({ proposal }: { proposal: ProposalView }) {
  if (proposal.diff.length === 0) return null;
  return (
    <section aria-label="Предложенные изменения">
      <h4>Предложенные изменения</h4>
      <details className="proposal-diff">
        <summary>Изменения модели ({proposal.diff.length})</summary>
        <ProposalChanges changes={proposal.diff} />
      </details>
    </section>
  );
}

function ProposalChanges({ changes }: { changes: ProposalView['diff'] }) {
  return (
    <>
      {changes.map((change, index) => (
        <section key={index} aria-label={change.path}>
          <h4>{change.path}</h4>
          <div className="proposal-diff-columns">
            <div>
              <h5>До</h5>
              <pre>{change.before ?? 'Отсутствует'}</pre>
            </div>
            <div>
              <h5>После</h5>
              <pre>{change.after ?? 'Отсутствует'}</pre>
            </div>
          </div>
        </section>
      ))}
    </>
  );
}

function ProposalUncertainty({ proposal }: { proposal: ProposalView }) {
  return (
    <>
      {proposal.gap && (
        <section aria-label="Недостающие сведения">
          <h4>Недостающие сведения</h4>
          <ReadableContent className="proposal-text" text={proposal.gap} />
        </section>
      )}
      {proposal.dependent_decision && (
        <section aria-label="Зависимое решение">
          <h4>Зависимое решение</h4>
          <ReadableContent className="proposal-text" text={proposal.dependent_decision} />
        </section>
      )}
      {proposal.unknown_conditions.length > 0 && (
        <section aria-label="Неизвестные условия">
          <h4>Неизвестные условия</h4>
          <ul>
            {distinctDisplayTexts(proposal.unknown_conditions).map((condition, index) => (
              <li key={index}>
                <ReadableContent text={condition} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

function ProposalTechnical({ proposal }: { proposal: ProposalView }) {
  return (
    <details className="proposal-technical">
      <summary>Технические сведения предложения</summary>
      <p>ID предложения: {proposal.proposal_id}</p>
      <p>Digest базы: {proposal.base_digest}</p>
      <p>Базовый Git HEAD: {proposal.base_head}</p>
      <p>Наблюдавшийся Git HEAD: {proposal.observed_head}</p>
      <p>Digest контекста: {proposal.input_digest ?? 'нет'}</p>
      <p>Digest кандидата: {proposal.candidate_digest ?? 'нет'}</p>
      <p>Digest review: {proposal.review_digest ?? 'нет'}</p>
      <p>Выбранный вид: {proposal.view_id}</p>
      {proposal.rationale && rationaleText(proposal) !== proposal.rationale && (
        <OriginalText text={proposal.rationale} label="Исходное обоснование" />
      )}
      {proposal.model_profile && (
        <>
          <h4>Профиль модели</h4>
          <pre className="proposal-text">{proposal.model_profile}</pre>
        </>
      )}
      <p>Затронутые объекты: {proposal.affected_ids.join(', ') || 'нет'}</p>
      <p>Затронутые виды: {proposal.affected_views.join(', ') || 'нет'}</p>
      {proposal.accepted_digest && <p>Digest принятого черновика: {proposal.accepted_digest}</p>}
    </details>
  );
}

const comparisonDiagnostics: Readonly<Record<string, string>> = {
  proposal_comparison_source_unavailable:
    'Источник текущей базы недоступен или не прошёл проверку. Сравнение недоступно.',
  proposal_comparison_unavailable: 'Текущая база не прошла проверку. Сравнение недоступно.',
  draft_version_conflict:
    'Черновик изменился после подготовки предложения. Требуется повторное рассмотрение.',
  git_head_conflict: 'Git HEAD изменился после подготовки предложения. Требуется проверка базы.',
};

function ProposalStaleComparison({ proposal }: { proposal: ProposalView }) {
  const comparison = proposal.stale_base;
  if (!comparison) return null;
  return (
    <section aria-label="Что изменилось с момента предложения">
      <h4>Что изменилось с момента предложения</h4>
      <p>Текущая база: черновик №{comparison.version}</p>
      {comparison.diagnostic && (
        <p role="alert" className="notice">
          {comparisonDiagnostics[comparison.diagnostic] ??
            'Сравнение с текущей базой недоступно. Требуется проверка основания.'}
        </p>
      )}
      <StaleChanges comparison={comparison} />
      <details className="proposal-technical">
        <summary>Технические сведения текущей базы</summary>
        <p>Digest текущей базы: {comparison.digest}</p>
        <p>Текущий Git HEAD: {comparison.observed_head ?? 'недоступен'}</p>
      </details>
    </section>
  );
}

function StaleChanges({ comparison }: { comparison: NonNullable<ProposalView['stale_base']> }) {
  if (comparison.diff.length > 0)
    return (
      <details className="proposal-diff">
        <summary>Изменения базы ({comparison.diff.length})</summary>
        <ProposalChanges changes={comparison.diff} />
      </details>
    );
  return comparison.diagnostic ? null : <p>Содержимое модели не изменилось.</p>;
}

function ProposalCoverage({ proposal }: { proposal: ProposalView }) {
  if (proposal.coverage.length === 0) return null;
  return (
    <section aria-label="Область рассмотрения">
      <details>
        <summary>Область рассмотрения</summary>
        <ul>
          {distinctDisplayTexts(proposal.coverage).map((item, index) => (
            <li key={index}>
              <ReadableContent text={item} />
            </li>
          ))}
        </ul>
      </details>
    </section>
  );
}

function ProposalDecisionAudit({ proposal }: { proposal: ProposalView }) {
  if (!proposal.decision_actor_name && !proposal.decision_actor_id && !proposal.decided_at)
    return null;
  return (
    <section aria-label="Решение архитектора">
      <h4>Решение архитектора</h4>
      <p>
        Решение принял:{' '}
        {proposal.decision_actor_name ?? proposal.decision_actor_id ?? 'автор не указан'}
      </p>
      {proposal.decided_at && (
        <p>
          Время решения:{' '}
          <time aria-label="Время решения" dateTime={proposal.decided_at}>
            {new Date(proposal.decided_at).toLocaleString('ru-RU')}
          </time>
        </p>
      )}
      {proposal.decision_actor_id && (
        <details className="proposal-technical">
          <summary>Идентификатор автора решения</summary>
          <p>{proposal.decision_actor_id}</p>
        </details>
      )}
    </section>
  );
}
