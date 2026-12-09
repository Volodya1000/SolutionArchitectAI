import { questionBlocksCompletion, type ClarificationView } from '../../shared/api/clarifications';
import { type Extraction } from '../../shared/api/extractions';
import { TaskLink } from '../../shared/ui/task-link';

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
        <p>
          Примите этот цикл в основание модели, выберите каталог и подготовьте первое предложение.
        </p>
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
