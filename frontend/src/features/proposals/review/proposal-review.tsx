import { DiscussionReview } from '../discussion/discussion-review';
import { TaskLink } from '../../../shared/ui/navigation/task-link';
import { ProposalDiagnostic } from './proposal-diagnostic';
import { CheckSummary } from '../../../shared/ui/labels/check-summary';
import { type ProposalView } from '../../../shared/api/resources/proposals';
import { useSavedSketch } from '../../../shared/api/queries/sketch-queries';
import { Button } from '../../../shared/ui/button';
import {
  displaySegments,
  distinctDisplayTexts,
  sameDisplayText,
} from '../../../shared/ui/content/display-text';
import { ReadableContent } from '../../../shared/ui/content/readable-content';
import { ProposalApplicability } from '../applicability/proposal-applicability';
import { ProposalClaims, ProposalEvidence, ProposalSources } from '../evidence/proposal-evidence';
import { ProposalDecisionAudit, ProposalTechnical } from './proposal-decision-details';
import { DialogueFollowup } from '../architecture-dialogue';
import { ProposalDiff, ProposalStaleComparison } from './proposal-diff';
import { rationaleText } from './proposal-format';
import { ProposalPublication } from './proposal-publication';
function RetryFirstDesign({ proposal }: { proposal: ProposalView }) {
  const basis = proposal.requirement;
  if (
    proposal.design_scope !== 'initial_architecture' ||
    !['failed', 'interrupted', 'cancelled'].includes(proposal.status) ||
    !('digest' in basis)
  )
    return null;
  const query = new URLSearchParams({
    run: basis.run_id,
    cycle: String(basis.cycle),
    resume: String(basis.resume_version),
  });
  if (proposal.parent_proposal_id)
    return (
      <TaskLink className="text-link" to={'/proposals/' + proposal.parent_proposal_id}>
        Вернуться к предыдущему варианту и уточнить замечание
      </TaskLink>
    );
  return (
    <TaskLink className="text-link" to={'/proposals?' + query.toString()}>
      Вернуться к требованиям и повторить проектирование
    </TaskLink>
  );
}

export function ProposalReview({
  proposal,
  taskId,
  compact = false,
}: {
  proposal: ProposalView;
  taskId: string;
  compact?: boolean;
}) {
  return (
    <>
      <ReviewHistory proposal={proposal} taskId={taskId} />
      <DialogueFollowup proposal={proposal} />
      <DiscussionReview proposal={proposal} />
      <ProposalExplanation proposal={proposal} />
      <ProposalSources proposal={proposal} taskId={taskId} />
      {(proposal.actions.includes('accept') || proposal.accepted_version) && (
        <CheckSummary base={proposal.base_version} />
      )}
      <ProposalUncertainty proposal={proposal} />
      <DialogueAssumptions proposal={proposal} />

      {'sources' in proposal.requirement && (
        <ProposalEvidence
          requirement={proposal.requirement}
          taskId={taskId}
          version={proposal.base_version}
          compact
        />
      )}

      {!proposal.first_design && <ProposalClaims proposal={proposal} taskId={taskId} />}
      <ProposalApplicability proposal={proposal} taskId={taskId} />
      <ProposalDiff proposal={proposal} compact={compact} />
      <ProposalStaleComparison proposal={proposal} />
      <ProposalCoverage proposal={proposal} />
      {proposal.diagnostics.length > 0 && (
        <section aria-label="Проверки и область покрытия">
          <h4>Проверки и область покрытия</h4>
          <ul>
            {proposal.diagnostics.map((diagnostic, index) => (
              <li key={index}>
                <ProposalDiagnostic diagnostic={diagnostic} />
              </li>
            ))}
          </ul>
        </section>
      )}
      <RetryFirstDesign proposal={proposal} />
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

function explanationParts(proposal: ProposalView) {
  const rationale = rationaleText(proposal);
  const split =
    rationale && !displaySegments(rationale).some((segment) => segment.code)
      ? (rationale.match(/^(.{1,220}?[.!?])\s+([\s\S]+)$/u) ??
        rationale.match(/^(.{150,220})\s+([\s\S]+)$/u))
      : null;
  const alternative =
    proposal.alternative && !sameDisplayText(proposal.alternative, rationale ?? '')
      ? proposal.alternative
      : null;
  return { rationale, split, alternative };
}

function ProposalExplanation({ proposal }: { proposal: ProposalView }) {
  const { rationale, split, alternative } = explanationParts(proposal);
  return (
    <>
      <section aria-label="Обоснование предложения">
        {rationale && (
          <>
            <h4>Обоснование</h4>
            <ReadableContent className="proposal-text" text={split?.[1] ?? rationale} />
          </>
        )}
        {(split || alternative) && (
          <details>
            <summary>Аргументы и альтернатива</summary>
            {split && <ReadableContent className="proposal-text" text={split[2]!} />}
            {alternative && (
              <>
                <h4>Альтернатива и последствия</h4>
                <ReadableContent className="proposal-text" text={alternative} />
              </>
            )}
          </details>
        )}
      </section>
      {proposal.question && (
        <>
          <h4>Вопрос архитектору</h4>
          <ReadableContent className="proposal-text" text={proposal.question} />
        </>
      )}
    </>
  );
}

function DialogueAssumptions({ proposal }: { proposal: ProposalView }) {
  const assumptions = proposal.dialogue_plan?.assumptions ?? [];
  return distinctDisplayTexts(assumptions)
    .filter(
      (text) => !proposal.unknown_conditions.some((condition) => sameDisplayText(condition, text)),
    )
    .map((text) => (
      <p key={text} className="evidence-warning">
        Допущение · {text}
      </p>
    ));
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

function ReviewHistory({ proposal, taskId }: { proposal: ProposalView; taskId: string }) {
  return (
    <>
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
      {proposal.feedback && proposal.design_scope !== 'architecture_dialogue' && (
        <>
          <h4>Что исправить</h4>
          <ReadableContent className="proposal-text" text={proposal.feedback} />
        </>
      )}
      {proposal.source_sketch_id && (
        <ProposalSketchSource taskId={taskId} sketchId={proposal.source_sketch_id} />
      )}
      {proposal.design_scope === 'architecture_dialogue' && proposal.feedback && (
        <details>
          <summary>История уточнения</summary>
          <ReadableContent text={proposal.feedback} />
        </details>
      )}
    </>
  );
}
