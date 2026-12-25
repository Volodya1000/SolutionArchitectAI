import { fixtureHash, fixtureId } from './test-network-fixtures';
import { http, HttpResponse } from 'msw';
import { extractionSchema, extractionSummarySchema } from './extractions';
import type { ExtractionRetryAvailability } from './extraction-retry';

export function mockExtractions(
  values: unknown[],
  matching: { active?: unknown; current_completed?: unknown; latest_completed?: unknown } = {},
) {
  const runs = values.map((value) => extractionSchema.parse(value));
  return [
    http.get('/api/extractions/:id/briefs', () => HttpResponse.json([])),
    http.get('/api/extractions/:id/requirement-refinements', () => HttpResponse.json([])),
    http.get('/api/extractions/:id/retry', () =>
      HttpResponse.json({
        eligible: false,
        attempts_used: 0,
        max_attempts: 2,
        expected_requests: 0,
        reason: 'error_not_retryable',
        phase: 'extraction',
        saved_requirements: 0,
        verified_requirements: 0,
        failure: null,
      } satisfies ExtractionRetryAvailability),
    ),
    http.get('/api/extractions/:id/clarifications', ({ params }) =>
      HttpResponse.json({
        ...{ conflict_assessments: [] },
        metadata: null,
        resume_version: 0,

        run_id: params.id,
        history_id: fixtureId('legacy'),
        cycle: 0,
        initialized: false,
        resume_pending: false,
        questions: [],
        decisions: [],
        risks: [],
        requirements: [],
        completed_cycles: [],
      }),
    ),
    http.get('/api/extractions/history', ({ request }) => {
      const query = new URL(request.url).searchParams;
      const offset = Number(query.get('offset') ?? 0);
      const limit = Number(query.get('limit') ?? 50);
      return HttpResponse.json({
        items: runs.slice(offset, offset + limit).map((run) => extractionSummarySchema.parse(run)),
        has_more: runs.length > offset + limit,
      });
    }),
    http.get('/api/extractions/matching', () =>
      HttpResponse.json({
        active: null,
        current_completed: null,
        latest_completed: null,
        ...matching,
      }),
    ),
    http.get('/api/extractions/:id/status', ({ params }) => {
      const run = runs.find((run) => run.id === params.id);
      return run
        ? HttpResponse.json(extractionSummarySchema.parse(run))
        : new HttpResponse(null, { status: 404 });
    }),
    http.get('/api/extractions/:id', ({ params }) => {
      const run = runs.find((run) => run.id === params.id);
      return run ? HttpResponse.json(run) : new HttpResponse(null, { status: 404 });
    }),
  ];
}

export function pinnedVersionHandlers() {
  const version = {
    file_id: fixtureId('file'),
    task_id: fixtureId('task'),
    version_id: fixtureId('v1'),
    sha256: fixtureHash('abc'),
    mime_type: 'text/markdown',
    size: 100,
    storage_key: 'fixture-key',
    original_name: 'BRD.md',
    uploaded_at: '2026-11-26T12:00:00Z',
  };
  return [
    http.get('/api/document-versions/' + version.version_id, () => HttpResponse.json(version)),
    http.get('/api/documents/' + version.file_id + '/versions', () => HttpResponse.json([version])),
  ];
}
