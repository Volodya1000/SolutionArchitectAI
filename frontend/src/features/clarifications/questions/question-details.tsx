import { DiscussButton } from '../discussion/discuss-button';
import { SourceGroupLabel } from '../../../shared/ui/labels/source-group-label';
import { groupSources } from '../../../shared/ui/labels/group-sources';
import { displayTitle, sourceLabel } from '../../../shared/ui/content/display-text';
import type { Requirement } from '../../../shared/api/resources/extractions';
import { displayText } from '../../../shared/ui/content/display-text';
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
  return (
    <>
      <p className="notice question-metadata">
        <span>{questionStatuses[question.status]}</span> ·{' '}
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
        <div className="question-context">
          <section>
            <QuestionRequirementLinks
              requirements={requirements}
              question={question}
              runId={runId}
            />
            <strong>Что известно из основания</strong>
            <ReadableContent text={question.basis} />
          </section>
          <section>
            <strong>Что нужно уточнить</strong>
            <Heading>{displayText(question.text)}</Heading>
            <strong>Риск и зависимое решение</strong>
            <p>{displayText(question.dependent_decision)}</p>
            <p className="notice">
              Решение принимает архитектор. Сохранённый ответ не подтверждает факт или замер.
            </p>
          </section>
        </div>
      )}
      {question.status === 'open' && (
        <DiscussButton
          subject={{
            kind: 'question',
            run_id: runId,
            question_id: question.id,
            revision: question.revision,
          }}
        />
      )}
      <QuestionBasisHistory question={question} />
      <details>
        <summary>Редакция вопроса</summary>
        <p>Ревизия {question.revision}</p>
      </details>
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
                  linkLabel={`Источник · ${sourceLabel(source)} · ${displayTitle(source.quote, 'Фрагмент', 80)}`}
                />
              ))}
            </div>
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
    return (
      <p key={id} className="question-requirement">
        {item && (
          <>
            <strong>Связанное требование</strong> · {displayText(item.normalized_text)}{' '}
          </>
        )}
        <Link
          className="text-link"
          to={`/requirements?run=${encodeURIComponent(runId)}&tab=requirements&requirement=${encodeURIComponent(id)}`}
        >
          {id === selectedRequirement
            ? 'Вернуться к выбранному требованию'
            : 'К связанному требованию ' + (index + 1)}
        </Link>
      </p>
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
