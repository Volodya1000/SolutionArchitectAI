import { questionSummary } from '../../../shared/ui/content/question-summary';
import {
  requirementDisplayText,
  requirementLabel,
} from '../../../shared/ui/labels/resource-labels';
import { SourceGroupLabel } from '../../../shared/ui/labels/source-group-label';
import { groupSources } from '../../../shared/ui/labels/group-sources';
import { displayText, displayTitle } from '../../../shared/ui/content/display-text';
import type { Requirement } from '../../../shared/api/resources/extractions';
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
  requirements = [],
}: {
  question: Question;
  runId: string;
  compactSources?: boolean;
  headingLevel?: 2 | 3;
  requirements?: Requirement[];
}) {
  const Heading = headingTags[headingLevel];
  const brief = questionSummary(question.text);
  return (
    <>
      <p className="notice question-metadata">
        <span>{questionStatuses[question.status]}</span>
        <span>{question.blocking ? 'Блокирующий' : 'Неблокирующий'}</span>
      </p>
      {unresolvedMandatoryConflict(question) ? (
        <ConflictDetails
          question={question}
          runId={runId}
          headingLevel={headingLevel}
          requirements={requirements}
        />
      ) : (
        <>
          <Heading>{displayText(brief)}</Heading>
          <div className="question-links">
            <QuestionRequirementLinks
              requirements={requirements}
              question={question}
              runId={runId}
            />
            {uniqueLocations(question).map((source, index, locations) => (
              <Link
                className="text-link"
                key={source.version_id + ':' + source.fragment_id}
                title={displayTitle(source.quote, 'Открыть источник', 80)}
                to={
                  '/documents?' +
                  new URLSearchParams({
                    version: source.version_id ?? '',
                    fragment: source.fragment_id,
                    run: runId,
                  }).toString()
                }
              >
                {locations.length > 1 ? `Цитата ${index + 1}` : 'Открыть цитату'}
              </Link>
            ))}
          </div>
          <QuestionReason question={question} requirements={requirements} brief={brief} />
        </>
      )}
      <QuestionBasisHistory question={question} />
      {question.revision > 1 && <p className="notice">Редакция вопроса · {question.revision}</p>}
      {question.sources.length > 0 && (
        <details>
          <summary>Источники вопроса: {question.sources.length}</summary>
          <p>Чтобы вернуться к вопросу, нажмите «Назад» в браузере.</p>
          {groupSources(question.sources).map(([key, entries], groupIndex) => (
            <div key={key}>
              <p className="notice">
                Источники · {groupIndex + 1} · <SourceGroupLabel source={entries[0]!.source} />
              </p>
              {entries.map(({ source, index }) => (
                <PinnedSource
                  returnId={question.id + ':' + question.revision + ':' + index}
                  key={`${source.fragment_id}:${index}`}
                  source={source}
                  runId={runId}
                  index={index}
                  count={question.sources.length}
                />
              ))}
            </div>
          ))}
        </details>
      )}
    </>
  );
}

function uniqueLocations(question: Question) {
  const locations = new Map<string, Question['sources'][number]>();
  for (const item of question.sources) {
    if (!item.version_id || !item.locator || item.status !== 'verified') continue;
    const key = item.version_id + ':' + item.fragment_id;
    if (!locations.has(key)) locations.set(key, item);
  }
  return [...locations.values()];
}

function QuestionBasisHistory({ question }: { question: Question }) {
  if (!question.previous_basis && question.previous_sources.length === 0) return null;
  return (
    <details>
      <summary>Изменение основания</summary>
      <p>Было: {displayText(question.previous_basis ?? 'Прежние источники')}</p>
      {question.previous_sources.map((source, index) => (
        <PinnedSource
          key={`${source.fragment_id}:${index}`}
          source={source}
          runId={null}
          index={index}
          count={question.previous_sources.length}
        />
      ))}
      <p>Стало: {displayText(question.basis)}</p>
    </details>
  );
}

function unresolvedMandatoryConflict(question: Question) {
  return question.mandatory_conflict_resolved ? null : question.mandatory_conflict;
}

function QuestionRequirementLinks({
  question,
  runId,
  requirements,
}: {
  question: Question;
  runId: string;
  requirements: Requirement[];
}) {
  const [search] = useSearchParams();
  const selectedRequirement = search.get('requirement');
  return question.requirement_ids.map((id, index) => {
    const item = requirements.find((r) => r.id === id);
    const label = item
      ? requirementLabel(item, requirements.indexOf(item))
      : 'Требование ' + (index + 1);
    return (
      <Link
        key={id}
        className="requirement-id"
        title={item?.normalized_text}
        aria-label={
          id === selectedRequirement
            ? 'Вернуться к выбранному требованию · ' + label
            : 'К связанному требованию · ' + label
        }
        to={`/requirements?run=${encodeURIComponent(runId)}&tab=requirements&requirement=${encodeURIComponent(id)}`}
      >
        {label}
      </Link>
    );
  });
}

function conflictPrompt(text: string) {
  const first = text.trim().split('\n')[0]!.trim();
  return first.match(/(?:^|\. )([^.?]+\?)$/u)?.[1] ?? first;
}

function ConflictDetails({
  question,
  runId,
  requirements,
  headingLevel,
}: {
  question: Question;
  runId: string;
  requirements: Requirement[];
  headingLevel: 2 | 3;
}) {
  const Heading = headingTags[headingLevel];
  const prompt = conflictPrompt(question.text);
  const longConflict = (question.mandatory_conflict?.length ?? 0) > 180;
  const cited =
    question.sources.length > 1 &&
    question.sources.every(
      (source) => source.status === 'verified' && question.text.includes(source.quote.trim()),
    );
  return (
    <>
      <Heading>{displayText(prompt)}</Heading>
      <div className="question-context">
        <section>
          <strong>Конфликтующие условия</strong>
          {cited ? (
            question.sources.map((source, index) => (
              <blockquote key={index} className="question-requirement">
                {source.quote}
              </blockquote>
            ))
          ) : (
            <p role="alert">{question.mandatory_conflict}</p>
          )}
        </section>
        <section>
          <strong>Решение архитектора</strong>
          <p>{displayText(question.dependent_decision)}</p>
          {cited && (
            <p role="alert" className="error-text">
              {longConflict
                ? 'Конфликт требует фактического решения.'
                : question.mandatory_conflict}
            </p>
          )}
          <QuestionRequirementLinks requirements={[]} question={question} runId={runId} />
        </section>
      </div>
      <details>
        <summary>Полный вопрос и основание</summary>
        <p className="conflict-original">{question.text}</p>
        <p className="conflict-original">{question.basis}</p>
        {cited && longConflict && <p>{question.mandatory_conflict}</p>}
        {requirements
          .filter((r) => question.requirement_ids.includes(r.id))
          .map((r) => (
            <ReadableContent key={r.id} text={r.normalized_text} />
          ))}
      </details>
    </>
  );
}

function QuestionReason({
  question,
  requirements,
  brief,
}: {
  question: Question;
  requirements: Requirement[];
  brief: string;
}) {
  const related = requirements.filter((r) => question.requirement_ids.includes(r.id));
  const explanation = (
    <ReadableContent
      text={question.basis.replace(/\s*\([^()\n]*\|\s*lines?\s+\d+[^()\n]*\)/giu, '')}
    />
  );
  return (
    <details className="question-more">
      <summary>Почему это важно</summary>
      <p>{displayText(question.dependent_decision)}</p>
      {related.length > 0 && (
        <ul>
          {related.map((r) => (
            <li key={r.id}>{displayText(requirementDisplayText(r))}</li>
          ))}
        </ul>
      )}
      {brief !== question.text || question.basis.length > 220 ? (
        <details>
          <summary>Полная формулировка и пояснение модели</summary>
          {brief !== question.text && <p>{displayText(question.text)}</p>}
          {explanation}
        </details>
      ) : (
        explanation
      )}
      <p className="notice">Решение принимает архитектор. В чате можно обсудить варианты.</p>
    </details>
  );
}
