import { Boxes, ListChecks, MessageCircle, Network, type LucideIcon } from 'lucide-react';
import { TaskLink as Link } from '../../shared/ui/navigation/task-link';
import type { TaskOverviewData } from '../../shared/api/resources/overview';

type Metric = TaskOverviewData['metrics'][number];
const plural = new Intl.PluralRules('ru');
const presentation = {
  requirements: {
    forms: ['требование в реестре', 'требования в реестре', 'требований в реестре'],
    icon: ListChecks,
    tone: 'violet',
  },
  questions: {
    forms: ['открытый вопрос', 'открытых вопроса', 'открытых вопросов'],
    icon: MessageCircle,
    tone: 'orange',
  },
  views: {
    forms: ['схема в модели', 'схемы в модели', 'схем в модели'],
    icon: Network,
    tone: 'blue',
  },
  artifacts: {
    forms: ['вид артефакта', 'вида артефактов', 'видов артефактов'],
    icon: Boxes,
    tone: 'violet',
  },
} satisfies Record<
  Metric['kind'],
  { forms: [string, string, string]; icon: LucideIcon; tone: string }
>;

export function OverviewMetrics({ metrics }: { metrics: Metric[] }) {
  return (
    <nav className="overview-metrics" aria-label="Показатели задачи">
      {metrics.map((metric) => {
        const { forms, icon: Icon, tone } = presentation[metric.kind];
        // Approval is external. The catalog size does not imply any file is populated.
        const count = metric.kind === 'artifacts' ? metric.expected_count : metric.count;
        const form = plural.select(count ?? 0);
        const label = forms[form === 'one' ? 0 : form === 'few' ? 1 : 2];
        return (
          <Link key={metric.kind} to={metric.href} className="overview-metric">
            <span>
              <strong>{count ?? '—'}</strong>
              <span className="overview-metric-label">{label}</span>
            </span>
            <span className={`overview-icon overview-tone-${tone}`} aria-hidden="true">
              <Icon size={18} />
            </span>
          </Link>
        );
      })}
    </nav>
  );
}
