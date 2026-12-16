import {
  zClarificationView,
  zProjectSummary,
  zTaskSummary,
} from '../src/shared/api/generated/zod.gen';
import { fixtureId } from '../src/shared/api/resources/test-network-fixtures';
import {
  failedExtraction,
  retryAvailable,
  retryTaskId,
} from '../src/features/requirements/extraction-retry-test-fixtures';

export { retryAvailable, retryTaskId };
export const run = {
  ...failedExtraction,
  requirements: Array.from({ length: 15 }, (_, index) => ({
    id: fixtureId(`retry-synthetic-requirement-${String(index)}`),
    category: 'functional',
    original_text: `Синтетический кандидат ${String(index + 1)}: сохранять исходные отчёты для проверки полноты.`,
    normalized_text: `Синтетический кандидат ${String(index + 1)}: сохранять исходные отчёты для проверки полноты.`,
    sources: [],
    status: 'needs_review',
  })),
};
const project = zProjectSummary.parse({
  project_id: retryTaskId,
  workspace_id: retryTaskId,
  title: 'Проверка обработки требований',
  can_create_tasks: false,
});
const task = zTaskSummary.parse({
  title: 'Неполный анализ после временного сбоя',
  binding: {
    task_id: retryTaskId,
    project_id: retryTaskId,
    workspace_id: retryTaskId,
    repository_id: retryTaskId,
    branch_ref: null,
    base_main_sha: null,
    head_sha: null,
    git_state: 'uninitialized',
  },
});
const clarifications = zClarificationView.parse({
  run_id: run.id,
  history_id: fixtureId('retry-synthetic-history'),
  initialized: false,
  questions: [],
  decisions: [],
  risks: [],
  requirements: [],
  completed_cycles: [],
  conflict_assessments: [],
  metadata: null,
});
export const extractionPath = `/api/tasks/${retryTaskId}/extractions/${run.id}`;
export const responses: Readonly<Record<string, unknown>> = {
  '/api/projects': [project],
  [`/api/projects/${retryTaskId}/tasks`]: [task],
  [`/api/tasks/${retryTaskId}`]: task.binding,
  '/api/model/connection': {
    model: 'component-fixture',
    endpoint: 'http://fake-llm:8000/v1',
    mode: 'fake',
    structured_mode: 'native_json_schema',
    config_digest: 'fixture',
  },
  '/api/preferences': { theme: 'light' },
  [`/api/tasks/${retryTaskId}/extractions/history`]: { items: [run], has_more: false },
  [extractionPath]: run,
  [`${extractionPath}/status`]: run,
  [`${extractionPath}/clarifications`]: clarifications,
  [`${extractionPath}/requirement-refinements`]: [],
  [`${extractionPath}/retry`]: retryAvailable,
};
