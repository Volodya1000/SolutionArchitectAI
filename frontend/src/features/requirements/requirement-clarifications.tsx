import { RevisionProvenance } from '../../shared/ui/content/revision-provenance';
import { type ReactNode } from 'react';
import { displayText, sameDisplayText } from '../../shared/ui/content/display-text';
import { TaskLink as Link } from '../../shared/ui/navigation/task-link';
import type { Decision, Question } from '../../shared/api/resources/clarifications';

export function RequirementClarifications({
  runId,
  requirementId,
  questions,
  decisions,
}: {
  runId: string;
  requirementId: string;
  questions: Question[];
  decisions: Decision[];
}) {
  const related = questions.filter((question) => question.requirement_ids.includes(requirementId));
  const conditions = decisions.filter(
    (decision) =>
      (decision.requirement_ids.includes(requirementId) ||
        related.some((question) => question.id === decision.question_id)) &&
      questions.some(
        (question) =>
          question.id === decision.question_id &&
          question.revision === decision.question_revision &&
          question.status !== 'open',
      ) &&
      decision.resolution !== 'rejected',
  );
  return (
    <>
      <QuestionChoices count={related.length}>
        {related.map((question) => (
          <p key={question.id}>
            <Link
              className="text-link"
              aria-label={`Открыть вопрос: ${displayText(question.text)}`}
              to={`/questions?run=${encodeURIComponent(runId)}&questions=all&question=${encodeURIComponent(question.id)}&requirement=${encodeURIComponent(requirementId)}#question-${question.id}`}
            >
              {question.status === 'assumed' ? 'Открыть допущение' : 'Открыть вопрос'}
              {related.length > 1 && <> · {displayText(question.text)}</>}
            </Link>
          </p>
        ))}
      </QuestionChoices>
      {conditions.map((decision) => (
        <div className="human-decision" key={decision.decision_id}>
          <strong>Добавленное условие архитектора</strong>
          <p>{displayText(decision.text)}</p>
          <p>
            Первоначальный автор: {decision.author} ·{' '}
            <time dateTime={decision.created_at}>
              {new Date(decision.created_at).toLocaleString('ru-RU')}
            </time>
          </p>
          <RevisionProvenance
            author={decision.revision_author}
            at={decision.revised_at}
            reason={decision.revision_reason}
          />
          {!sameDisplayText(decision.text, decision.basis) && (
            <p>Основание: {displayText(decision.basis)}</p>
          )}
          {decision.run_id !== runId && (
            <p className="notice">
              Происхождение:{' '}
              <Link
                className="text-link"
                to={`/questions?run=${encodeURIComponent(decision.run_id)}&questions=all#decision-${decision.decision_id}`}
              >
                Решение из другого анализа
              </Link>
            </p>
          )}
        </div>
      ))}
    </>
  );
}

function QuestionChoices({ count, children }: { count: number; children: ReactNode }) {
  if (count <= 1) return <>{children}</>;
  return (
    <details>
      <summary>Вопросы и допущения ({count})</summary>
      {children}
    </details>
  );
}
