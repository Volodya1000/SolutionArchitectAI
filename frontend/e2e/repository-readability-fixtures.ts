import {
  zDraftBaseReview,
  zDraftPublicationReview,
  zProjectSummary,
  zPublicationResult,
  zRepositoryHistory,
  zTaskSummary,
} from '../src/shared/api/generated/zod.gen';
import { fixtureId } from '../src/shared/api/resources/test-network-fixtures';

export const taskId = fixtureId('repository-readability-browser');
export const head = 'b'.repeat(40);
export const oldBase = 'a'.repeat(40);
export const digest = 'c'.repeat(64);
const operationId = fixtureId('repository-readability-operation');
const conflictOperationId = fixtureId('repository-readability-conflict');
const project = zProjectSummary.parse({
  project_id: taskId,
  workspace_id: taskId,
  title: 'Система формирования отчётности',
  can_create_tasks: false,
});
const task = zTaskSummary.parse({
  title: 'Ежедневная загрузка справочника подразделений',
  binding: {
    task_id: taskId,
    project_id: taskId,
    workspace_id: taskId,
    repository_id: taskId,
    branch_ref: `refs/heads/task/${taskId}`,
    base_main_sha: oldBase,
    head_sha: head,
    git_state: 'ready',
  },
});
export const receipt = zPublicationResult.parse({
  operation_id: operationId,
  task_id: taskId,
  draft_version: 1,
  commit_sha: head,
  tree_sha: 'd'.repeat(40),
  model_digest: digest,
});
export const diagnostic = `Task branch moved from ${oldBase} to ${head}; operation ${conflictOperationId}`;
export const history = zRepositoryHistory.parse({
  status: {
    binding: task.binding,
    observed_head: head,
    published_head: head,
    published_draft_version: 1,
    draft_version: 2,
    draft_base: oldBase,
    pending_operations: [],
  },
  observed_main_head: oldBase,
  drafts: [2, 1].map((version) => ({
    version,
    base_head: oldBase,
    model_digest: digest,
    valid: true,
    author_name: 'Архитектор',
    created_at: '2026-12-09T12:00:00Z',
  })),
  publications: [
    {
      reason: 'Публикуем исходную редакцию справочника',
      author_name: 'Архитектор',
      created_at: '2026-12-09T12:00:00Z',
      observed_head: head,
      operation: {
        operation_id: operationId,
        task_id: taskId,
        draft_version: 1,
        expected_head: oldBase,
        stage: 'completed',
        outcome: 'succeeded',
        recovery_status: 'ready',
        inputs_ready: true,
        planned_sha: head,
        result: receipt,
        error: null,
        diagnostic: null,
        operation_url: `/api/tasks/${taskId}/architecture/operations/${operationId}`,
      },
    },
    {
      reason: 'Предыдущая попытка публикации до сверки основания',
      author_name: 'Архитектор',
      created_at: '2026-12-09T11:00:00Z',
      observed_head: head,
      operation: {
        operation_id: conflictOperationId,
        task_id: taskId,
        draft_version: 1,
        expected_head: oldBase,
        stage: 'completed',
        outcome: 'conflict',
        recovery_status: 'ready',
        inputs_ready: true,
        planned_sha: null,
        result: null,
        error: {
          code: 'publication_head_mismatch',
          message: 'Git HEAD changed',
          operation_id: conflictOperationId,
          status_code: 409,
        },
        diagnostic,
        operation_url: `/api/tasks/${taskId}/architecture/operations/${conflictOperationId}`,
      },
    },
  ],
});
const entity = fixtureId('repository-readability-schedule');
const diff = {
  from_sha: head,
  to_sha: digest,
  entities: [{ collection: 'objects', id: entity, change: 'changed', fields: ['name'] }],
  files: [
    {
      path: `objects/${entity}.json`,
      change: 'changed',
      before: JSON.stringify({ id: entity, name: 'Загрузка справочника в 06:00 UTC' }),
      after: JSON.stringify({ id: entity, name: 'Загрузка справочника в 06:05 UTC' }),
    },
  ],
};
const review = zDraftBaseReview.parse({
  task_id: taskId,
  draft_version: 2,
  old_base: oldBase,
  new_head: head,
  draft_digest: digest,
  head_model_digest: digest,
  diff,
  reviewed_diff_digest: digest,
});
const publicationReview = zDraftPublicationReview.parse({
  task_id: taskId,
  draft_version: 2,
  draft_base: oldBase,
  draft_digest: digest,
  current_draft_version: 2,
  current_draft_base: oldBase,
  current_draft_digest: digest,
  expected_head: head,
  head_model_digest: digest,
  diff,
  requires_base_review: true,
  reviewed_diff_digest: digest,
});
export const responses: Readonly<Record<string, unknown>> = {
  '/api/projects': [project],
  [`/api/projects/${taskId}/tasks`]: [task],
  [`/api/tasks/${taskId}`]: task.binding,
  '/api/model/connection': {
    model: 'component-fixture',
    endpoint: 'http://fake-llm:8000/v1',
    mode: 'fake',
    structured_mode: 'native_json_schema',
    output_limit: 6912,
    config_digest: 'fixture',
  },
  '/api/preferences': { theme: 'light' },
  [`/api/tasks/${taskId}/architecture/history`]: history,
  [`/api/tasks/${taskId}/architecture-draft/base-review`]: review,
  [`/api/tasks/${taskId}/architecture/publication-review`]: publicationReview,
};
