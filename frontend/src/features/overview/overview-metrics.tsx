import { Boxes, ListChecks, MessageCircle, Network, type LucideIcon } from 'lucide-react';
import { TaskLink as Link } from '../../shared/ui/navigation/task-link';
import type { TaskOverviewData } from '../../shared/api/resources/overview';

type Metric = TaskOverviewData['metrics'][number];
const presentation: Readonly<
  Record<Metric['kind'], { label: string; icon: LucideIcon; tone: string }>
> = {
  requirements: { label: 'Требований в реестре', icon: ListChecks, tone: 'violet' },
  questions: { label: 'Открытых вопросов', icon: MessageCircle, tone: 'orange' },
  views: { label: 'Видов архитектуры', icon: Network, tone: 'blue' },
  artifacts: { label: 'Готовых итоговых артефактов', icon: Boxes, tone: 'green' },
};

export function OverviewMetrics({ metrics }: { metrics: Metric[] }) {
  return (
    <nav className="overview-metrics" aria-label="Показатели задачи">
      {metrics.map((metric) => {
        const { label, icon: Icon, tone } = presentation[metric.kind];
        return (
          <Link key={metric.kind} to={metric.href} className="overview-metric">
            <span>
              <strong>
                {metric.count}
                {metric.expected_count !== null && <small> из {metric.expected_count}</small>}
              </strong>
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
