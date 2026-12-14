import { useQuery } from '@tanstack/react-query';
import { proposalIndexOptions } from '../../shared/api/queries/workspace-queries';
import { useTaskScope } from '../../shared/api/scope/task-context';
import { displayText, sameDisplayText } from '../../shared/ui/content/display-text';
import { ReadableContent } from '../../shared/ui/content/readable-content';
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
    summary: 'Откройте сохранённые виды и материалы выбранной редакции.',
    label: 'К архитектуре',
  },
};

export function NextAction({ overview }: { overview: TaskOverviewData }) {
  const action = overview.next_action;
  const question = action.question;
  const pending = useReadyProposal(overview);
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
        <span className="overview-step-role">
          {question ? 'Вопрос к архитектору' : 'Ваш следующий шаг'}
        </span>
        <h2 id="overview-step-title">{displayText(content.title)}</h2>
        {!sameDisplayText(content.title, content.summary) && (
          <ReadableContent text={content.summary} />
        )}
        {question && <RelatedRequirements requirements={question.requirements} />}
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
      title: action.question?.text ?? 'Откройте вопрос архитектору',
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
}: {
  requirements: TaskOverviewData['questions'][number]['requirements'];
}) {
  const first = requirements[0];
  if (!first) return null;
  const remaining = requirements.slice(1);
  return (
    <>
      <p className="overview-related-requirement">
        <strong>Связанное требование:</strong> {displayText(first.text)}
      </p>
      {remaining.length > 0 && (
        <details className="overview-related-requirements">
          <summary>Ещё связанных требований: {remaining.length}</summary>
          {remaining.map((requirement) => (
            <p className="overview-related-requirement" key={requirement.id}>
              {displayText(requirement.text)}
            </p>
          ))}
        </details>
      )}
    </>
  );
}

function useReadyProposal(overview: TaskOverviewData) {
  const scope = useTaskScope();
  const model = overview.architecture;
  const reviewable =
    overview.next_action.kind === 'view_architecture' &&
    model?.selected_analysis_matches &&
    model.valid;
  const proposals = useQuery({
    ...proposalIndexOptions(scope.key, scope.taskId),
    enabled: !!reviewable,
  });
  return (
    reviewable &&
    proposals.isSuccess &&
    proposals.data.find(
      (item) => item.status === 'ready' && item.base_version === model.draft_version,
    )
  );
}
