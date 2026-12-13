import { type ClarificationView, questionBlocksCompletion } from './clarifications';
import { pdfLayoutWarning } from './documents';
import type { Extraction } from './extractions';

export function fragmentCoverageReady(coverage: Extraction['coverage']) {
  if (coverage.total_fragments <= 0 || coverage.processed_fragments !== coverage.total_fragments)
    return false;
  const warnings = new Set(coverage.warnings);
  if (warnings.size === 1 && warnings.has(pdfLayoutWarning)) return true;
  return (
    coverage.complete &&
    coverage.warnings.every((warning) => warning === 'cross_part_semantic_review_required')
  );
}

export function processingComplete({ coverage, progress }: Extraction) {
  return (
    progress.total_parts > 0 &&
    progress.completed_parts === progress.total_parts &&
    fragmentCoverageReady(coverage)
  );
}

export function readyForDesign(run: Extraction, view: ClarificationView) {
  return (
    run.status === 'completed' &&
    processingComplete(run) &&
    run.id === view.run_id &&
    view.initialized &&
    !view.resume_pending &&
    view.metadata?.coverage?.complete !== false &&
    view.completed_cycles.filter((cycle) => cycle.cycle === view.cycle).length === 1 &&
    !view.questions.some(questionBlocksCompletion)
  );
}
