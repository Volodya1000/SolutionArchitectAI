import {
  questionBlocksCompletion,
  type ClarificationView,
  type Question,
} from '../../shared/api/clarifications';
import { useClarifications } from '../../shared/api/use-clarifications';
import { QueryError } from '../../shared/ui/query-error';
import { AnswerForm } from './answer-form';
import { HumanDecision } from './decision';
import { QuestionDetails } from './question-details';
import { ClarificationRisks } from './risks';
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

export function ClarificationQuestions({
  view,
  compactSources = false,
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
  const blockers = view.questions.filter(questionBlocksCompletion).length;
  return (
    <section className="clarifications" aria-label="Уточнения требований">
      <div className="section-heading">
        <h2>Уточнения A-01</h2>
        <span className="notice" role="status">
          Блокирующих вопросов: {blockers}
        </span>
      </div>
      <p className="notice">
        Цикл {view.cycle + 1}
        {view.resume_pending ? ' · Продолжение поставлено в очередь' : ''}
      </p>
      {questions.length === 0 && (
        <p className="notice">{emptyQuestionsMessage(view.questions.length, filter)}</p>
      )}
      <ConflictDiagnostics view={view} />
      {questions.map((question) => (
        <section
          className="surface-card clarification-card"
          aria-label={question.text}
          id={`question-${question.id}`}
          tabIndex={-1}
          key={question.id}
        >
          <QuestionDetails
            question={question}
            runId={view.run_id}
            compactSources={compactSources}
          />
          {view.decisions
            .filter((decision) => decision.question_id === question.id)
            .map((decision) => (
              <HumanDecision
                key={decision.decision_id}
                decision={decision}
                tabbed={tabbed}
                displayRunId={view.run_id}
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
      <details>
        <summary>Завершённые циклы: {view.completed_cycles.length}</summary>
        <p className="version-meta">История {view.history_id}</p>
        {view.completed_cycles.map((cycle) => (
          <p key={cycle.cycle}>
            Цикл {cycle.cycle + 1} · {new Date(cycle.completed_at).toLocaleString('ru-RU')}
          </p>
        ))}
      </details>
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
