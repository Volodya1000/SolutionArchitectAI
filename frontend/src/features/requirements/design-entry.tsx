import { readyForDesign } from '../../shared/api/resources/analysis-readiness';
import type { ClarificationView } from '../../shared/api/resources/clarifications';
import { type Extraction } from '../../shared/api/resources/extractions';
import { TaskLink } from '../../shared/ui/navigation/task-link';

export function DesignEntry({
  run,
  view,
}: {
  run: Extraction;
  view: ClarificationView | undefined;
}) {
  if (!view || !readyForDesign(run, view)) return null;
  const query = new URLSearchParams({
    run: run.id,
    cycle: String(view.cycle),
    resume: String(view.resume_version),
  });
  return (
    <TaskLink className="button button-primary" to={`/proposals?${query.toString()}`}>
      Перейти к проектированию
    </TaskLink>
  );
}
