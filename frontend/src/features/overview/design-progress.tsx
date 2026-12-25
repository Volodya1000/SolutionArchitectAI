import { Check, FileText, Layers, ListChecks, MessageCircle, type LucideIcon } from 'lucide-react';
import { TaskLink as Link } from '../../shared/ui/navigation/task-link';
import type { TaskOverviewData } from '../../shared/api/resources/overview';

type Stage = {
  title: string;
  description?: string | undefined;
  icon: LucideIcon;
  state: 'done' | 'current' | 'pending';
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
        <span className="overview-count" data-complete={done === stages.length}>
          <span>
            {done} из {stages.length}
          </span>{' '}
          этапов
        </span>
      </div>
      <p className="overview-description">
        {done === stages.length
          ? 'Черновик со схемами готов к просмотру.'
          : 'От загрузки документа до первой схемы в черновике.'}
      </p>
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
      <div className="overview-followup">
        <Link className="text-link" to="/artifacts">
          Открыть итоговые артефакты
        </Link>
        <p>
          Проверки и публикация в Git выполняются отдельно. Согласование проходит вне приложения.
        </p>
        <div>
          <Link className="text-link" to="/checks">
            Проверить решение
          </Link>
          <Link className="text-link" to="/repository">
            Публикация и репозиторий
          </Link>
        </div>
      </div>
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
    label: noQuestions ? 'Нет открытых вопросов' : 'Не завершено',
    href: answering ? overview.next_action.href : overview.links.questions,
  };
}

function designStages(overview: TaskOverviewData, proposal: string | undefined): Stage[] {
  return [...initialStages(overview), architectureStage(overview, proposal)];
}

function architectureStage(overview: TaskOverviewData, proposal: string | undefined): Stage {
  const model = overview.architecture;
  const active = isDesignStage(overview);
  const ready = active && model?.valid && model.selected_analysis_matches && model.views_count > 0;
  return {
    title: 'Спроектировать архитектуру',
    icon: Layers,
    state: ready ? 'done' : active ? 'current' : 'pending',
    label: ready ? 'Схемы готовы' : designLabel(model, proposal),
    description: proposal
      ? 'Сравните изменения. Принятие создаст новую редакцию черновика.'
      : 'Откройте проектирование и примите предложение, чтобы получить схемы.',
    href: ready
      ? '/model?draft=' + model.draft_version + '&tab=diagram'
      : proposalLink(overview, proposal),
  };
}

function designLabel(model: TaskOverviewData['architecture'], proposal?: string) {
  if (proposal) return 'Проверить предложение';
  if (model && !model.selected_analysis_matches) return 'Другая версия';
  if (model && !model.valid) return 'Проверьте черновик';
  return 'К проектированию';
}

function proposalLink(overview: TaskOverviewData, proposal?: string) {
  if (proposal) return '/proposals/' + proposal;
  const run = overview.selected_analysis;
  return run ? '/proposals?run=' + run.id : '/proposals';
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
  const run = overview.selected_analysis;
  return (
    run?.status === 'completed' &&
    run.coverage_complete &&
    !run.open_questions_count &&
    !run.blocking_questions_count
  );
}
