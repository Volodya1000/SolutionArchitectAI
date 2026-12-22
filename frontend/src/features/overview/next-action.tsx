import { questionSummary } from '../../shared/ui/content/question-summary';
import { displayText, sameDisplayText } from '../../shared/ui/content/display-text';
import { ReadableContent } from '../../shared/ui/content/readable-content';
import type { useReadyProposal } from './use-ready-proposal';
import { MessageCircle, Route } from 'lucide-react';
import { TaskLink as Link } from '../../shared/ui/navigation/task-link';
import type { TaskOverviewData } from '../../shared/api/resources/overview';
import { Button } from '../../shared/ui/button';

type ActionKind = TaskOverviewData['next_action']['kind'];
type ActionContent = { title: string; summary: string; label: string };
const actions: Readonly<Record<Exclude<ActionKind, 'answer_question'>, ActionContent>> = {
  upload_documents: {
    title: 'Загрузите исходный BRD',
    summary: 'Добавьте документ с бизнес-требованиями, чтобы начать анализ задачи.',
    label: 'Загрузить BRD',
  },
  view_documents: {
    title: 'Откройте исходные документы',
    summary:
      'Для этой задачи доступен просмотр. Загрузка и запуск анализа требуют права на изменение.',
    label: 'К документам',
  },
  start_analysis: {
    title: 'Определите требования',
    summary: 'Выберите версии документов и запустите анализ. Результат сохранится в истории.',
    label: 'Начать анализ',
  },
  view_analysis: {
    title: 'Проверьте выбранный анализ',
    summary: 'Откройте требования, источники и состояние выполнения анализа.',
    label: 'Открыть анализ',
  },
  view_architecture: {
    title: 'Проверьте состояние архитектуры',
    summary: 'Откройте сохранённые схемы и материалы выбранной редакции.',
    label: 'К архитектуре',
  },
};

export function NextAction({
  overview,
  pending,
}: {
  overview: TaskOverviewData;
  pending: ReturnType<typeof useReadyProposal>;
}) {
  const action = overview.next_action;
  const question = action.question;
  const content = pending
    ? {
        title: 'Проверьте предложение к черновику №' + pending.base_version,
        summary:
          pending.requirement.title +
          ' · Сравните изменения с основанием и примите решение. Просмотр не меняет черновик.',
        label: 'Сравнить изменения',
      }
    : nextActionContent(overview);
  const Icon = question ? MessageCircle : Route;
  return (
    <section className="overview-next-action" aria-labelledby="overview-step-title">
      <span className="overview-icon overview-tone-violet" aria-hidden="true">
        <Icon size={18} />
      </span>
      <div className="overview-step-copy">
        <span className={question ? 'overview-pill overview-tone-orange' : 'overview-step-role'}>
          {question ? 'Нужен ответ архитектора' : 'Ваш следующий шаг'}
        </span>
        <h2 id="overview-step-title">{displayText(content.title)}</h2>
        {!sameDisplayText(content.title, content.summary) && (
          <ReadableContent text={content.summary} />
        )}
        {question && overview.selected_analysis && (
          <RelatedRequirements
            requirements={question.requirements}
            runId={overview.selected_analysis.id}
          />
        )}
      </div>
      <Button asChild>
        <Link to={pending ? '/proposals/' + pending.proposal_id : action.href}>
          {content.label}
        </Link>
      </Button>
    </section>
  );
}

function nextActionContent(overview: TaskOverviewData): ActionContent {
  const action = overview.next_action;
  if (action.kind === 'answer_question')
    return {
      title: action.question
        ? questionSummary(action.question.text)
        : 'Откройте вопрос архитектору',
      summary:
        action.question?.dependent_decision ?? 'Проверьте основание вопроса и сохраните решение.',
      label: 'Ответить на вопрос',
    };
  if (
    action.kind === 'view_analysis' &&
    overview.selected_analysis?.status === 'waiting_input' &&
    overview.selected_analysis.resume_pending
  )
    return {
      title: 'Анализ продолжится автоматически',
      summary: 'Ответы сохранены. Продолжение анализа поставлено в очередь.',
      label: 'Открыть ход анализа',
    };
  return actions[action.kind];
}

function RelatedRequirements({
  requirements,
  runId,
}: {
  runId: string;
  requirements: TaskOverviewData['questions'][number]['requirements'];
}) {
  const first = requirements[0];
  if (!first) return null;
  const remaining = requirements.slice(1);
  return (
    <>
      <p className="overview-related-requirement">
        <strong>Связанное требование:</strong>{' '}
        <Link className="text-link" to={`/requirements?run=${runId}&requirement=${first.id}`}>
          {displayText(first.text)}
        </Link>
      </p>
      {remaining.length > 0 && (
        <details className="overview-related-requirements">
          <summary>Ещё связанных требований: {remaining.length}</summary>
          {remaining.map((requirement) => (
            <p className="overview-related-requirement" key={requirement.id}>
              <Link
                className="text-link"
                to={`/requirements?run=${runId}&requirement=${requirement.id}`}
              >
                {displayText(requirement.text)}
              </Link>
            </p>
          ))}
        </details>
      )}
    </>
  );
}
