import type { DocumentVersion } from '../../shared/api/resources/documents';
import {
  emptyOverview,
  fixtureId,
  storedModelProfileFixture,
} from '../../shared/api/resources/test-network-fixtures';
import {
  createdAt,
  documentVersionId,
  memoryEntry,
  memorySnapshot,
  taskId,
} from './memory-test-fixtures';

export const storedFile: DocumentVersion = {
  file_id: memoryEntry().sources[0]!.document_id,
  version_id: documentVersionId,
  task_id: taskId,
  original_name: 'BRD-04.md',
  storage_key: 'test/original',
  size: 80,
  sha256: 'a'.repeat(64),
  mime_type: 'text/markdown',
  uploaded_at: createdAt,
};

export const changedFile: DocumentVersion = {
  ...storedFile,
  version_id: fixtureId('newer'),
  sha256: 'b'.repeat(64),
  uploaded_at: '2026-12-11T10:00:00Z',
  storage_key: 'test/newer',
};

export const firstText = 'R-02. Экран вызывает сервис по HTTPS через порт 443.';
export const secondText = 'R-02. Экран вызывает сервис по HTTPS через порт 8443.';

export function savedChoice() {
  const entry = memoryEntry();
  entry.display_title = 'Вызов сервиса';
  entry.decision.proposal = entry.rationale = 'Использовать HTTPS через порт 443.';
  entry.decision.alternative = 'Прямой вызов каталога с экрана обошёл бы сервис залов.';
  entry.requirements[0]!.original_text = firstText;
  entry.requirements[0]!.normalized_text = firstText;
  entry.sources[0]!.original_name = storedFile.original_name;
  entry.sources[0]!.quote = firstText;
  return { ...memorySnapshot(2), entry };
}

export function analyzed(file: DocumentVersion, text: string) {
  return {
    id: fixtureId(file.version_id),
    status: 'completed',
    version_ids: [file.version_id],
    created_at: file.uploaded_at,
    error_code: null,
    model: 'fake',
    model_profile: storedModelProfileFixture,
    prompt_version: 'extract-6',
    contract_version: 'requirements-1',
    pipeline_versions: null,
    current_pipeline_versions: null,
    progress: { completed_parts: 1, total_parts: 1 },
    coverage: { complete: true, warnings: [], total_fragments: 1, processed_fragments: 1 },
    requirements: [
      {
        id: fixtureId('requirement-' + file.version_id),
        category: 'functional',
        original_text: text,
        normalized_text: text,
        status: 'needs_review',
        sources: [
          {
            file_id: file.file_id,
            version_id: file.version_id,
            fragment_id: fixtureId('introduction'),
            sha256: file.sha256,
            locator: { kind: 'lines', start: 1, end: 1, section: '' },
            status: 'verified',
            quote: text,
            reason: null,
          },
        ],
      },
    ],
  };
}

export function overview(modelId: string, latestId: string) {
  return {
    ...emptyOverview(taskId, 'Карточка зала'),
    architecture: {
      draft_version: 2,
      valid: true,
      analysis_id: modelId,
      cycle: 2,
      selected_analysis_matches: modelId === latestId,
      last_valid_version: 2,
      views: [],
      views_count: 0,
      has_more_views: false,
      available_artifacts: [],
    },
    selected_analysis: {
      id: latestId,
      model: 'fake',
      status: 'completed',
      created_at: changedFile.uploaded_at,
      resume_pending: false,
      cycle: 2,
      resume_version: 4,
      requirements_count: 1,
      open_questions_count: 0,
      questions_count: 0,
      blocking_questions_count: 0,
      coverage_complete: true,
      href: '/requirements?run=' + latestId,
    },
  };
}
