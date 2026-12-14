import {
  Boxes,
  Check,
  FileText,
  GitBranch,
  Layers,
  ListChecks,
  MessageCircle,
  ShieldCheck,
  Stamp,
  type LucideIcon,
} from 'lucide-react';
import { TaskLink as Link } from '../../shared/ui/navigation/task-link';
import type { TaskOverviewData } from '../../shared/api/resources/overview';

type Stage = {
  title: string;
  description?: string | undefined;
  icon: LucideIcon;
  state: 'done' | 'current' | 'pending' | 'unknown';
  label: string;
  href?: string;
};

export function DesignProgress({
  overview,
  proposal,
}: {
  overview: TaskOverviewData;
  proposal: string | undefined;
}) {
  const stages = designStages(overview, proposal);
  const done = stages.filter((stage) => stage.state === 'done').length;
  return (
    <section className="overview-card" aria-labelledby="overview-progress-title">
      <div className="overview-card-heading">
        <h2 id="overview-progress-title">Ход проектирования</h2>
        <span className="overview-count">
          {done} из {stages.length}
        </span>
      </div>
      <div className="overview-progress" aria-hidden="true">
        {stages.map((stage) => (
          <span key={stage.title} className={`is-${stage.state}`} />
        ))}
      </div>
      <ol className="overview-stages">
        {stages.map((stage) => (
          <li
            key={stage.title}
            aria-current={stage.state === 'current' ? 'step' : undefined}
            className={`overview-stage is-${stage.state}`}
          >
            {stage.href ? (
              <Link to={stage.href}>
                <StageContent stage={stage} />
              </Link>
            ) : (
              <div>
                <StageContent stage={stage} />
              </div>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}

function StageContent({ stage }: { stage: Stage }) {
  const Icon = stage.state === 'done' ? Check : stage.icon;
  return (
    <>
      <span className="overview-stage-icon" aria-hidden="true">
        <Icon size={14} />
      </span>
      <span className="overview-stage-copy">
        <strong>{stage.title}</strong>
        {stage.state !== 'done' && stage.description && (
          <span className="overview-description">{stage.description}</span>
        )}
      </span>
      <span className="overview-stage-status">{stage.label}</span>
    </>
  );
}

function initialStages(overview: TaskOverviewData): Stage[] {
  const hasDocument = overview.documents_count > 0;
  return [
    {
      title: 'Изучить исходный документ',
      description: 'Добавьте BRD, чтобы выбрать версию для анализа.',
      icon: FileText,
      state: hasDocument ? 'done' : 'current',
      label: hasDocument ? 'Загружен' : 'К документам',
      href: overview.links.documents,
    },
    analysisStage(overview),
    clarificationStage(overview),
  ];
}

function clarificationStage(overview: TaskOverviewData): Stage {
  const run = overview.selected_analysis;
  const answering = overview.next_action.kind === 'answer_question';
  const noQuestions =
    run?.status === 'completed' &&
    run.open_questions_count === 0 &&
    run.blocking_questions_count === 0;
  return {
    title: 'Уточнить требования',
    description: noQuestions
      ? undefined
      : run
        ? `Открытых вопросов: ${run.open_questions_count}. Блокирующих условий: ${run.blocking_questions_count}. Сохраните решение, чтобы продолжить анализ.`
        : 'После анализа проверьте вопросы и сохраните решения.',
    icon: MessageCircle,
    state: noQuestions ? 'done' : answering ? 'current' : 'pending',
    label: noQuestions ? 'Нет вопросов' : 'Не завершено',
    href: answering ? overview.next_action.href : overview.links.questions,
  };
}

function designStages(overview: TaskOverviewData, proposal: string | undefined): Stage[] {
  const designing = isDesignStage(overview);
  return [
    ...initialStages(overview),
    {
      title: 'Спроектировать архитектуру',
      description: proposal
        ? 'Сравните изменения. Принятие создаст новую редакцию черновика.'
        : overview.architecture
          ? 'Откройте схемы, чтобы проверить состав и связи модели.'
          : 'Перейдите от анализа к проектированию, чтобы создать рабочий черновик.',
      icon: Layers,
      state: designing ? 'current' : 'pending',
      label: overview.architecture?.valid
        ? 'Черновик №' + overview.architecture.draft_version
        : 'Состояние модели',
      href: proposal
        ? '/proposals/' + proposal
        : designing
          ? overview.next_action.href
          : overview.links.architecture,
    },
    {
      title: 'Проверить решение',
      icon: ShieldCheck,
      state: 'unknown',
      label: 'К проверкам',
      href: '/checks',
    },
    {
      title: 'Опубликовать редакцию',
      icon: GitBranch,
      state: 'unknown',
      label: 'К репозиторию',
      href: '/repository',
    },
    {
      title: 'Согласовать результат',
      icon: Stamp,
      state: 'unknown',
      label: 'Недоступно',
    },
    {
      title: 'Открыть итоговые артефакты',
      icon: Boxes,
      state: 'pending',
      label: 'Состав комплекта',
      href:
        overview.metrics.find((metric) => metric.kind === 'artifacts')?.href ??
        '#overview-artifacts',
    },
  ];
}

function analysisStage(overview: TaskOverviewData): Stage {
  const run = overview.selected_analysis;
  const analyzing =
    overview.next_action.kind === 'start_analysis' || overview.next_action.kind === 'view_analysis';
  const completed = run?.status === 'completed';
  const analysisComplete = completed && run.coverage_complete;
  return {
    title: 'Определить требования',
    description: run
      ? 'Сверьте реестр с источниками, чтобы выявить пропуски.'
      : 'Запустите анализ, чтобы получить реестр требований и вопросы.',
    icon: ListChecks,
    state: analysisComplete ? 'done' : analyzing ? 'current' : 'pending',
    label: analysisComplete ? 'Анализ выполнен' : completed ? 'Проверьте полноту' : 'Не завершено',
    href: overview.links.analysis ?? overview.links.documents,
  };
}

function isDesignStage(overview: TaskOverviewData) {
  return (
    overview.next_action.kind === 'view_architecture' ||
    (overview.selected_analysis?.status === 'completed' &&
      overview.selected_analysis.coverage_complete &&
      !overview.selected_analysis.open_questions_count &&
      !overview.selected_analysis.blocking_questions_count)
  );
}
