import { displayText, sameDisplayText } from '../../../shared/ui/content/display-text';
import { ReadableContent } from '../../../shared/ui/content/readable-content';
import { type Question } from '../../../shared/api/resources/clarifications';
import { PinnedSource } from '../discussion/discussion-subject';
import { useSearchParams } from 'react-router';
import { TaskLink as Link } from '../../../shared/ui/navigation/task-link';

const questionStatuses = { open: 'Открыт', assumed: 'Допущение', answered: 'Дан ответ' };
const headingTags = { 2: 'h2', 3: 'h3' } as const;

export function QuestionDetails({
  question,
  runId,
  headingLevel = 3,
}: {
  question: Question;
  runId: string;
  compactSources?: boolean;
  headingLevel?: 2 | 3;
}) {
  const Heading = headingTags[headingLevel];
  return (
    <>
      <Heading>{displayText(question.text)}</Heading>
      <p className="notice question-metadata">
        <span>{questionStatuses[question.status]}</span> ·{' '}
        <span>{question.blocking ? 'Блокирующий' : 'Неблокирующий'}</span>
      </p>
      {!sameDisplayText(question.text, question.dependent_decision) &&
        !sameDisplayText(question.basis, question.dependent_decision) && (
          <p className="question-dependent">{displayText(question.dependent_decision)}</p>
        )}
      {!sameDisplayText(question.text, question.basis) && <ReadableContent text={question.basis} />}
      <QuestionRequirementLinks question={question} runId={runId} />
      {unresolvedMandatoryConflict(question) && (
        <p className="notice error-text" role="alert">
          {question.mandatory_conflict}
        </p>
      )}
      <QuestionBasisHistory question={question} />
      <details>
        <summary>Редакция вопроса</summary>
        <p>Ревизия {question.revision}</p>
      </details>
      {question.sources.length > 0 && (
        <details>
          <summary>Источники вопроса: {question.sources.length}</summary>
          {question.sources.map((source, index) => (
            <PinnedSource key={`${source.fragment_id}:${index}`} source={source} runId={runId} />
          ))}
        </details>
      )}
    </>
  );
}

function QuestionBasisHistory({ question }: { question: Question }) {
  if (!question.previous_basis && question.previous_sources.length === 0) return null;
  return (
    <details>
      <summary>Изменение основания</summary>
      <p>Было: {displayText(question.previous_basis ?? 'Прежние источники')}</p>
      {question.previous_sources.map((source, index) => (
        <PinnedSource key={`${source.fragment_id}:${index}`} source={source} runId={null} />
      ))}
      <p>Стало: {displayText(question.basis)}</p>
    </details>
  );
}

function unresolvedMandatoryConflict(question: Question) {
  return question.mandatory_conflict_resolved ? null : question.mandatory_conflict;
}

function QuestionRequirementLinks({ question, runId }: { question: Question; runId: string }) {
  const [search] = useSearchParams();
  const selectedRequirement = search.get('requirement');
  return (
    <>
      {' '}
      {selectedRequirement && question.requirement_ids.includes(selectedRequirement) && (
        <p>
          <Link
            className="text-link"
            to={`/requirements?run=${encodeURIComponent(runId)}&tab=requirements&requirement=${encodeURIComponent(selectedRequirement)}`}
          >
            Вернуться к выбранному требованию
          </Link>
        </p>
      )}
      {question.requirement_ids
        .filter((id) => id !== selectedRequirement)
        .map((id, index) => (
          <p key={id}>
            <Link
              className="text-link"
              to={`/requirements?run=${encodeURIComponent(runId)}&tab=requirements&requirement=${encodeURIComponent(id)}`}
            >
              К связанному требованию {index + 1}
            </Link>
          </p>
        ))}
    </>
  );
}
