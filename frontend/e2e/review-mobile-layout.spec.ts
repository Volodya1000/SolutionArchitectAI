import { expect, test } from '@playwright/test';
import {
  zClarificationView,
  zDocumentVersionView,
  zExtractionHistory,
  zExtractionSummary,
  zExtractionView,
  zProjectSummary,
  zTaskSummary,
} from '../src/shared/api/generated/zod.gen';
import { defaultTaskId } from '../src/shared/api/scope/task-address';
import {
  clarificationModelProfileFixture,
  fixtureHash,
  fixtureId,
  storedModelProfileFixture,
} from '../src/shared/api/resources/test-network-fixtures';

const source = {
  file_id: fixtureId('layout-file'),
  version_id: fixtureId('immutable-version'),
  sha256: fixtureHash('source-hash'),
  fragment_id: fixtureId('source-fragment'),
  locator: {
    kind: 'lines',
    start: 28,
    end: 28,
    section: 'Требования к сохранности и восстановлению финансовых отчётов',
  },
  quote: 'После восстановления пользователь не должен видеть продажи вне текущего окна.',
  status: 'verified',
  reason: null,
};
const version = zDocumentVersionView.parse({
  file_id: source.file_id,
  version_id: source.version_id,
  sha256: source.sha256,
  task_id: defaultTaskId,
  original_name: 'BRD-retention.md',
  uploaded_at: '2026-11-26T12:00:00Z',
  mime_type: 'text/markdown',
  size: 256,
  storage_key: 'layout-fixture',
});
const pipelineVersions = {
  clarification_contract_version: 'clarification-1',
  clarification_prompt_version: 'clarify-4',
  clarification_review_prompt_version: 'clarification-review-1',
  conflict_assessment_prompt_version: 'conflict-assessment-1',
  extraction_context_contract_version: 'source-aliases-1',
  extraction_contract_version: 'extraction-1',
  extraction_prompt_version: 'extract-4',
  structured_prompt_version: 'structured-3',
};
const run = zExtractionView.parse({
  id: fixtureId('layout-run'),
  status: 'failed',
  progress: { completed_parts: 4, total_parts: 4 },
  error_code: 'json_invalid',
  created_at: '2026-11-27T00:00:00Z',
  model: 'layout-readonly',
  version_ids: [source.version_id],
  analysis_scope: '',
  configuration_current: true,
  pipeline_versions: pipelineVersions,
  current_pipeline_versions: pipelineVersions,
  contract_version: pipelineVersions.extraction_contract_version,
  prompt_version: pipelineVersions.extraction_prompt_version,
  model_profile: { ...storedModelProfileFixture, model: 'layout-readonly' },
  coverage: { complete: true, total_fragments: 62, processed_fragments: 62, warnings: [] },
  requirements: Array.from({ length: 50 }, (_, index) => ({
    id: fixtureId(`layout-requirement-${index}`),
    category: 'functional',
    original_text: source.quote,
    normalized_text:
      'Продажи неизменяемы после передачи. Для восстановления требуются резервные копии сроком на 7 суток. После восстановления пользователь не должен видеть продажи вне текущего окна. '.repeat(
        3,
      ),
    sources: [source],
    status: 'needs_review',
  })),
});
const summary = zExtractionSummary.parse(run);
const history = zExtractionHistory.parse({ items: [summary], has_more: false });
const clarifications = zClarificationView.parse({
  run_id: run.id,
  history_id: fixtureId('layout-history'),
  cycle: 0,
  initialized: false,
  resume_pending: false,
  questions: [],
  decisions: [],
  risks: [],
  requirements: [],
  completed_cycles: [],
  conflict_assessments: [],
  metadata: {
    conflict_assessment_prompt_version: pipelineVersions.conflict_assessment_prompt_version,
    context_digest: fixtureHash('layout-context'),
    contract_version: pipelineVersions.clarification_contract_version,
    model_profile: { ...clarificationModelProfileFixture, name: 'layout-readonly' },
    prompt_version: pipelineVersions.clarification_prompt_version,
    review_prompt_version: pipelineVersions.clarification_review_prompt_version,
    review_start_requests: 0,
    coverage: {
      total_fragments: 62,
      reviewed_fragments: 0,
      total_history: 0,
      reviewed_history: 0,
      model_requests: 0,
      complete: false,
      unreviewed_fragment_ids: [source.fragment_id],
      unreviewed_question_ids: [],
    },
  },
});

test('a narrow results workspace keeps warning and tabs fixed while the table scrolls to source evidence', async ({
  page,
}, testInfo) => {
  const project = zProjectSummary.parse({
    project_id: fixtureId('layout-project'),
    workspace_id: fixtureId('layout-workspace'),
    title: 'Проверка мобильного реестра',
    can_create_tasks: false,
  });
  const task = zTaskSummary.parse({
    title: 'Проверка исходных требований',
    binding: {
      task_id: defaultTaskId,
      project_id: project.project_id,
      workspace_id: project.workspace_id,
      repository_id: fixtureId('layout-repository'),
      branch_ref: `refs/heads/task/${defaultTaskId}`,
      base_main_sha: null,
      head_sha: null,
      git_state: 'ready',
    },
  });
  const responses: Readonly<Record<string, unknown>> = {
    '/api/projects': [project],
    [`/api/projects/${project.project_id}/tasks`]: [task],
    '/api/chats': [],
    '/api/model/connection': {
      model: 'layout-readonly',
      endpoint: 'http://fake-llm:8000/v1',
      mode: 'fake',
      structured_mode: 'native_json_schema',
      config_digest: 'fixture',
    },
    '/api/preferences': { theme: 'light' },
    '/api/extractions/history': history,
    [`/api/document-versions/${source.version_id}`]: version,
    [`/api/documents/${source.file_id}/versions`]: [version],
    [`/api/extractions/${run.id}/status`]: summary,
    [`/api/extractions/${run.id}`]: run,
    [`/api/extractions/${run.id}/clarifications`]: clarifications,
    [`/api/extractions/${run.id}/requirement-refinements`]: [],
    [`/api/extractions/${run.id}/retry`]: {
      eligible: false,
      attempts_used: 0,
      max_attempts: 2,
      expected_requests: 0,
      reason: 'error_not_retryable',
    },
  };
  await page.route(
    (url) => url.pathname.startsWith('/api/'),
    async (route) => {
      const request = route.request();
      expect(request.method()).toBe('GET');
      const payload = responses[new URL(request.url()).pathname];
      expect(payload).toBeDefined();
      await route.fulfill({ json: payload });
    },
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/requirements?run=${run.id}`);
  const table = page.getByRole('table', { name: 'Кандидаты требований' });
  await expect(table).toBeVisible();
  const workspace = page.locator('.workspace-content');
  expect(await workspace.evaluate((element) => element.scrollWidth)).toBeLessThanOrEqual(
    await workspace.evaluate((element) => element.clientWidth),
  );
  const warning = page.getByRole('alert').filter({ hasText: 'Проверка уточнений не завершена' });
  await expect(warning).toContainText('проверено 0 из 62 фрагментов');
  const tabs = page.getByRole('tablist', { name: 'Результаты анализа' });
  await tabs.scrollIntoViewIfNeeded();
  const row = page.locator(`#requirement-${run.requirements[0]!.id}`);
  const sourceLink = row.getByRole('link', { name: /^Открыть цитату ·/ });
  await sourceLink.focus();
  await expect(sourceLink).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(row.getByText('Оригинал цитаты', { exact: true })).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(row.getByRole('button', { name: 'Обсудить', exact: true })).toBeFocused();
  const tableScroll = page.locator('.table-scroll');
  expect(await tableScroll.evaluate((element) => element.scrollWidth)).toBeLessThanOrEqual(
    await tableScroll.evaluate((element) => element.clientWidth),
  );
  expect(await tableScroll.evaluate((element) => element.scrollLeft)).toBe(0);
  expect(await workspace.evaluate((element) => element.scrollLeft)).toBe(0);
  for (const element of [warning, tabs, ...(await tabs.getByRole('tab').all()), sourceLink]) {
    const bounds = await element.boundingBox();
    if (!bounds) throw new Error('Expected the result element bounds');
    expect(bounds.x).toBeGreaterThanOrEqual(0);
    expect(bounds.x + bounds.width).toBeLessThanOrEqual(390);
  }
  await expect(sourceLink).toHaveAttribute(
    'href',
    `/documents?version=${source.version_id}&fragment=${source.fragment_id}&run=${run.id}&returnTo=${encodeURIComponent(`/requirements?run=${run.id}&category=all&requirement=${run.requirements[0]!.id}`)}`,
  );
  await page.screenshot({ path: testInfo.outputPath('narrow-source-evidence.png') });
});
