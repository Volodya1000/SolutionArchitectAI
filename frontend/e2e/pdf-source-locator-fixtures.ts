import {
  zDocumentVersionView,
  zParsedDocument,
  zProjectSummary,
  zTaskSummary,
} from '../src/shared/api/generated/zod.gen';
import { fixtureHash, fixtureId } from '../src/shared/api/resources/test-network-fixtures';

export const taskId = fixtureId('pdf-locator-task');
export const runId = fixtureId('pdf-locator-run');
export const firstId = fixtureId('pdf-locator-first');
export const nextId = fixtureId('pdf-locator-next');
export const version = zDocumentVersionView.parse({
  task_id: taskId,
  file_id: fixtureId('pdf-locator-file'),
  version_id: fixtureId('pdf-locator-version'),
  sha256: fixtureHash('pdf-locator-source'),
  mime_type: 'application/pdf',
  size: 123,
  original_name: 'Сохранённые строки исходных требований.pdf',
  uploaded_at: '2026-12-11T12:00:00Z',
  storage_key: 'fixture-only',
});
const parsed = zParsedDocument.parse({
  file_id: version.file_id,
  version_id: version.version_id,
  sha256: version.sha256,
  parser_version: 'pdf-test-fixture',
  text: 'R-03 Хранить продажи за последние 30 календарных дней, включая текущий\nдень, по UTC.',
  fragments: [
    {
      fragment_id: firstId,
      text: 'R-03 Хранить продажи за последние 30 календарных дней, включая текущий',
      locator: { kind: 'page', start: 1, end: 1, section: '', path: 'page/1/line/34' },
    },
    {
      fragment_id: nextId,
      text: 'день, по UTC.',
      locator: { kind: 'page', start: 1, end: 1, section: '', path: 'page/1/line/35' },
    },
  ],
  warnings: ['pdf_layout_and_tables_require_manual_review'],
  structure: null,
});
const project = zProjectSummary.parse({
  project_id: taskId,
  workspace_id: taskId,
  title: 'Проверка адресуемых источников PDF',
  can_create_tasks: false,
});
const task = zTaskSummary.parse({
  title: 'Сохранённая версия исходного документа',
  binding: {
    task_id: taskId,
    project_id: taskId,
    workspace_id: taskId,
    repository_id: taskId,
    branch_ref: null,
    head_sha: null,
    base_main_sha: null,
    git_state: 'uninitialized',
  },
});
const root = `/api/tasks/${taskId}`;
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
  [`${root}/document-versions/${version.version_id}`]: version,
  [`${root}/document-versions/${version.version_id}/parsed`]: parsed,
  [`${root}/document-versions/${version.version_id}/addendum-sources`]: [],
  [`${root}/document-versions/${version.version_id}/addendums`]: [],
  [`${root}/documents/${version.file_id}/versions`]: [version],
};
