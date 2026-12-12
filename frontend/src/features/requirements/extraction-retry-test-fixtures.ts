import { extractionSchema } from '../../shared/api/resources/extractions';
import type { ExtractionRetryAvailability } from '../../shared/api/resources/extraction-retry';
import {
  fixtureId,
  storedModelProfileFixture,
} from '../../shared/api/resources/test-network-fixtures';

export const retryTaskId = fixtureId('extraction-retry-task');
export const otherRetryTaskId = fixtureId('other-extraction-retry-task');
export const failedExtraction = extractionSchema.parse({
  id: fixtureId('failed-retry-run'),
  status: 'failed',
  progress: { completed_parts: 2, total_parts: 8 },
  error_code: 'unavailable',
  created_at: '2026-12-11T12:00:00Z',
  model: 'component-fixture',
  model_profile: storedModelProfileFixture,
  contract_version: 'requirements-1',
  prompt_version: 'extract-4',
  pipeline_versions: null,
  current_pipeline_versions: null,
  version_ids: [],
  coverage: {
    complete: false,
    processed_fragments: 48,
    total_fragments: 189,
    warnings: [
      'pdf_layout_and_tables_require_manual_review',
      'cross_part_semantic_review_required',
      'unknown_source_warning',
    ],
  },
  requests: 12,
  requirements: [],
});
export const retryAvailable: ExtractionRetryAvailability = {
  eligible: true,
  attempts_used: 0,
  max_attempts: 2,
  expected_requests: 12,
  reason: null,
  failure: null,
  phase: 'extraction',
  saved_requirements: 0,
  verified_requirements: 0,
};
