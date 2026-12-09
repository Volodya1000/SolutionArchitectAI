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
import { TaskLink as Link } from '../../shared/ui/task-link';
import type { TaskOverviewData } from '../../shared/api/overview';

type Stage = {
  title: string;
  description: string;
  icon: LucideIcon;
  state: 'done' | 'current' | 'pending' | 'unknown';
  label: string;
  href?: string;
};

export function DesignProgress({ overview }: { overview: TaskOverviewData }) {
  const stages = designStages(overview);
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
          <li key={stage.title} className={`overview-stage is-${stage.state}`}>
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
      <p className="overview-progress-note">
        Отмечены только этапы, подтверждённые сохранёнными данными. Завершение анализа не означает
        согласование архитектуры.
      </p>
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
        <span className="overview-description">{stage.description}</span>
      </span>
      <span className="overview-stage-status">{stage.label}</span>
    </>
  );
}

function initialStages(overview: TaskOverviewData): Stage[] {
  const run = overview.selected_analysis;
  const hasDocument = overview.documents_count > 0;
  const analysisComplete = run?.status === 'completed' && run.coverage_complete;
  return [
    {
      title: 'Изучить исходный документ',
      description: 'Откройте BRD, исходные версии и границы системы.',
      icon: FileText,
      state: hasDocument ? 'done' : 'current',
      label: hasDocument ? 'Загружен' : 'К документам',
      href: overview.links.documents,
    },
    {
      title: 'Определить требования',
      description: 'Проверьте результат анализа и формулировки по источникам.',
      icon: ListChecks,
      state: analysisComplete ? 'done' : 'pending',
      label: analysisComplete ? 'Анализ выполнен' : 'Не завершено',
      href: overview.links.analysis ?? overview.links.documents,
    },
    clarificationStage(overview),
  ];
}

function clarificationStage(overview: TaskOverviewData): Stage {
  const run = overview.selected_analysis;
  const noQuestions =
    run?.status === 'completed' &&
    run.open_questions_count === 0 &&
    run.blocking_questions_count === 0;
  return {
    title: 'Уточнить требования',
    description: run
      ? `Открытых вопросов: ${run.open_questions_count}. Блокирующих условий: ${run.blocking_questions_count}.`
      : 'После анализа проверьте вопросы и сохраните решения.',
    icon: MessageCircle,
    state: noQuestions ? 'done' : run ? 'current' : 'pending',
    label: noQuestions ? 'Нет вопросов' : 'Не завершено',
    href: overview.links.questions,
  };
}

function designStages(overview: TaskOverviewData): Stage[] {
  return [
    ...initialStages(overview),
    {
      title: 'Спроектировать архитектуру',
      description: 'Проверьте сохранённые виды и основание рабочей модели.',
      icon: Layers,
      state: 'pending',
      label: 'Состояние модели',
      href: overview.links.architecture,
    },
    {
      title: 'Проверить решение',
      description: 'Сводка архитектурных проверок в обзоре пока недоступна.',
      icon: ShieldCheck,
      state: 'unknown',
      label: 'Нет сводки',
    },
    {
      title: 'Опубликовать редакцию',
      description: 'Публикация выполняется отдельным действием в предложении.',
      icon: GitBranch,
      state: 'unknown',
      label: 'Нет сводки',
    },
    {
      title: 'Согласовать результат',
      description: 'Финальное согласование пока не доступно в приложении.',
      icon: Stamp,
      state: 'unknown',
      label: 'Недоступно',
    },
    {
      title: 'Открыть итоговые артефакты',
      description: 'Проверьте семь ожидаемых результатов и доступные промежуточные данные.',
      icon: Boxes,
      state: 'pending',
      label: 'Состав комплекта',
      href: '#overview-artifacts',
    },
  ];
}
