import {
  questionBlocksCompletion,
  type ClarificationView,
} from '../../shared/api/resources/clarifications';
import { type Extraction } from '../../shared/api/resources/extractions';
import { TaskLink } from '../../shared/ui/navigation/task-link';

export function DesignEntry({
  run,
  view,
}: {
  run: Extraction;
  view: ClarificationView | undefined;
}) {
  if (!view || !ready(run, view)) return null;
  const query = new URLSearchParams({
    run: run.id,
    cycle: String(view.cycle),
    resume: String(view.resume_version),
  });
  return (
    <section className="waiting-notice" aria-label="Анализ готов к проектированию">
      <div>
        <strong>Анализ завершён</strong>
      </div>
      <TaskLink to={`/proposals?${query.toString()}`}>Перейти к проектированию</TaskLink>
    </section>
  );
}
function ready(run: Extraction, view: ClarificationView) {
  return (
    run.status === 'completed' &&
    run.coverage.complete &&
    view.initialized &&
    !view.resume_pending &&
    view.completed_cycles.some((cycle) => cycle.cycle === view.cycle) &&
    !view.questions.some(questionBlocksCompletion)
  );
}
