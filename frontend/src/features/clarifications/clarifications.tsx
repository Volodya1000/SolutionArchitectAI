import { useQuestionList } from './questions/use-question-list';
import { QuestionIndex } from './questions/question-index';
import { DiscussButton } from './discussion/discuss-button';
import {
  questionBlocksCompletion,
  type ClarificationView,
  type Question,
} from '../../shared/api/resources/clarifications';
import { useClarifications } from '../../shared/api/queries/use-clarifications';
import { QueryError } from '../../shared/ui/feedback/query-error';
import { AnswerForm } from './answers/answer-form';
import { HumanDecision } from './questions/decision';
import { QuestionDetails } from './questions/question-details';
import { ClarificationRisks } from './questions/risks';
import { ConflictDiagnostics } from './conflict-diagnostics';

export type QuestionFilter = 'all' | 'open' | 'blocking';

export function Clarifications({ runId }: { runId: string }) {
  const query = useClarifications(runId);
  if (query.isPending) return <p role="status">Загружаем уточнения…</p>;
  if (!query.data)
    return (
      <QueryError
        error={query.error}
        retry={() => {
          void query.refetch();
        }}
      />
    );
  return (
    <>
      {query.isError && (
        <QueryError
          error={query.error}
          retry={() => {
            void query.refetch();
          }}
        />
      )}
      <ClarificationContent view={query.data} />
    </>
  );
}

export function ClarificationContent({ view }: { view: ClarificationView }) {
  return (
    <>
      <ClarificationQuestions view={view} compactSources />
      <ClarificationRisks view={view} />
    </>
  );
}

function ProgressNotice({ view, tabbed }: { view: ClarificationView; tabbed: boolean }) {
  const blockers = view.questions.filter(questionBlocksCompletion).length;
  return (
    <>
      <div className="section-heading" hidden={tabbed}>
        <h2>Уточнения A-01</h2>
        <span className="notice" role="status">
          Блокирующих вопросов: {blockers}
        </span>
      </div>
      {view.resume_pending && !blockers && (
        <p className="notice">Продолжение поставлено в очередь</p>
      )}
    </>
  );
}

export function ClarificationQuestions({
  view,
  filter = 'all',
  tabbed = false,
  selectedQuestionId = null,
}: {
  view: ClarificationView;
  compactSources?: boolean;
  filter?: QuestionFilter;
  tabbed?: boolean;
  selectedQuestionId?: string | null;
}) {
  const questions = view.questions.filter(
    (question) => question.id === selectedQuestionId || matchesQuestionFilter(question, filter),
  );
  const headingLevel = tabbed ? 2 : 3;
  const { active, entries } = useQuestionList(view, questions, selectedQuestionId, tabbed);
  return (
    <section className="clarifications" aria-label="Уточнения требований">
      <ProgressNotice view={view} tabbed={tabbed} />
      {questions.length === 0 && (
        <p className="notice">{emptyQuestionsMessage(view.questions.length, filter)}</p>
      )}
      <ConflictDiagnostics view={view} headingLevel={headingLevel} />
      <div className={active ? 'question-workbench' : undefined}>
        {active && <QuestionIndex questions={questions} active={active} runId={view.run_id} />}
        {entries.map((question) => (
          <section
            className="surface-card clarification-card"
            aria-label={question.text}
            id={`question-${question.id}`}
            tabIndex={-1}
            key={question.id}
          >
            <QuestionDetails
              requirements={view.requirements}
              question={question}
              runId={view.run_id}
              headingLevel={headingLevel}
            />
            {question.status === 'open' && (
              <DiscussButton
                subject={{
                  kind: 'question',
                  run_id: view.run_id,
                  question_id: question.id,
                  revision: question.revision,
                }}
              />
            )}
            {view.decisions
              .filter((decision) => decision.question_id === question.id)
              .map((decision) => (
                <HumanDecision
                  key={decision.decision_id}
                  decision={decision}
                  tabbed={tabbed}
                  displayRunId={view.run_id}
                  requirementIds={question.requirement_ids}
                />
              ))}
            {(question.status === 'open' ||
              (question.status === 'assumed' && question.mandatory_conflict)) && (
              <AnswerForm
                question={question}
                runId={view.run_id}
                sourceVersions={[
                  ...new Map(
                    question.sources.flatMap((source) =>
                      source.version_id && source.sha256
                        ? [
                            [
                              source.version_id,
                              { version_id: source.version_id, sha256: source.sha256 },
                            ] as const,
                          ]
                        : [],
                    ),
                  ).values(),
                ]}
              />
            )}
          </section>
        ))}
      </div>
      {view.completed_cycles.length > 0 && (
        <details>
          <summary>Завершённые циклы: {view.completed_cycles.length}</summary>
          <p className="version-meta">История {view.history_id}</p>
          {view.completed_cycles.map((cycle) => (
            <p key={cycle.cycle}>
              Цикл {cycle.cycle + 1} · {new Date(cycle.completed_at).toLocaleString('ru-RU')}
            </p>
          ))}
        </details>
      )}
    </section>
  );
}

function matchesQuestionFilter(question: Question, filter: QuestionFilter): boolean {
  if (filter === 'open') return question.status === 'open';
  return filter !== 'blocking' || questionBlocksCompletion(question);
}

function emptyQuestionsMessage(total: number, filter: QuestionFilter): string {
  if (total === 0) return 'Вопросов пока нет.';
  return filter === 'blocking' ? 'Блокирующих вопросов нет.' : 'Открытых вопросов нет.';
}
