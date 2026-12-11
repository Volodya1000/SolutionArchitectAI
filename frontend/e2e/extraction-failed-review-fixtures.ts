import { zClarificationView, zExtractionView } from '../src/shared/api/generated/zod.gen';
import {
  clarificationModelProfileFixture,
  fixtureHash,
  fixtureId,
} from '../src/shared/api/resources/test-network-fixtures';
import { extractionPath, responses, retryAvailable, run } from './extraction-retry-fixtures';

export const failedReviewRun = zExtractionView.parse({
  ...run,
  error_code: 'evidence_invalid',
  progress: { completed_parts: 8, total_parts: 8 },
  coverage: {
    complete: false,
    processed_fragments: 189,
    total_fragments: 189,
    warnings: [
      'pdf_layout_and_tables_require_manual_review',
      'cross_part_semantic_review_required',
    ],
  },
  requirements: Array.from({ length: 53 }, (_, index) => ({
    ...run.requirements[0],
    id: fixtureId(`review-failed-candidate-${String(index)}`),
    original_text: `Синтетический кандидат ${String(index + 1)}: сохранять исходный отчёт для проверки полноты.`,
    normalized_text: `Синтетический кандидат ${String(index + 1)}: сохранять исходный отчёт для проверки полноты.`,
  })),
});
const review = zClarificationView.parse({
  run_id: run.id,
  history_id: fixtureId('failed-review-history'),
  initialized: false,
  questions: [],
  decisions: [],
  risks: [],
  requirements: [],
  completed_cycles: [],
  conflict_assessments: [],
  metadata: {
    context_digest: fixtureHash('failed-review-context'),
    model_profile: clarificationModelProfileFixture,
    prompt_version: 'clarify-4',
    conflict_assessment_prompt_version: null,
    review_prompt_version: 'clarify-review-1',
    review_start_requests: 0,
    coverage: {
      complete: false,
      reviewed_fragments: 58,
      total_fragments: 189,
      reviewed_history: 0,
      total_history: 0,
      unreviewed_fragment_ids: Array.from(
        { length: 131 },
        (_, index) => `fixture-fragment-${String(index + 59)}`,
      ),
      unreviewed_question_ids: [],
    },
  },
});
export const failedReviewResponses: Readonly<Record<string, unknown>> = {
  ...responses,
  [extractionPath]: failedReviewRun,
  [`${extractionPath}/status`]: failedReviewRun,
  [`${extractionPath}/clarifications`]: review,
  [`${extractionPath}/retry`]: {
    ...retryAvailable,
    eligible: false,
    attempts_used: 1,
    reason: 'error_not_retryable',
  },
};
