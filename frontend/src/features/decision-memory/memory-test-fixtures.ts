import type { DecisionMemory, MemoryEntry } from '../../shared/api/resources/decision-memory';

export const taskId = '10000000-0000-4000-8000-000000000002';
export const firstChatId = '20000000-0000-4000-8000-000000000001';
export const secondChatId = '20000000-0000-4000-8000-000000000002';
export const messageId = '30000000-0000-4000-8000-000000000001';
export const decisionId = '40000000-0000-4000-8000-000000000002';
export const documentVersionId = '50000000-0000-4000-8000-000000000001';
export const requirementId = '60000000-0000-4000-8000-000000000002';
export const componentId = '70000000-0000-4000-8000-000000000002';
export const createdAt = '2026-12-10T10:00:00Z';
export const rationale =
  'Источник готовит полный справочник к 05:45. Требования разделяют события продаж и ежедневное обновление.';
export const decisionTitle = 'Загрузка справочника';

export function memoryEntry(version = 1): MemoryEntry {
  const source = {
    alias: null,
    evidence_reason: null,
    external_document_id: null,
    external_version_id: null,
    locator: null,
    media_type: null,
    parse_digest: null,
    parser_version: null,
    size_bytes: null,
    id: '80000000-0000-4000-8000-000000000002',
    document_id: '90000000-0000-4000-8000-000000000001',
    version_id: documentVersionId,
    fragment_id: 'a0000000-0000-4000-8000-000000000002',
    path: 'BRD.md',
    section: 'Функциональные требования · R-02',
    sha256: 'a'.repeat(64),
    original_name: 'BRD.md',
    evidence_status: 'verified' as const,
    quote:
      'Получать полный справочник подразделений каждый день в 06:00; закончить обновление до 06:15.',
  };
  return {
    applicable: true,
    display_title: `${decisionTitle} · R-02`,
    rationale,
    decision: {
      id: decisionId,
      revision: version,
      status: 'accepted',
      freshness: 'stale',
      proposal: `Component ${componentId} is responsible for requirement ${requirementId} revision ${version}: Получать полный справочник\n${rationale}`,
      alternative: 'Опрос продаж по HTTP потребовал бы отсутствующего интерфейса.',
      approval: { status: 'not_requested', note: 'Не запрошено' },
      provenance: {
        kind: 'ai',
        author: 'Gemini',
        basis: ['R-02'],
        source_ids: [source.id],
        requirement_refs: [],
        rule_refs: [],
        decision_refs: [],
        subject_refs: [],
      },
      requirement_refs: [{ id: requirementId, revision: version }],
      rule_refs: [],
      subject_refs: [{ kind: 'object', id: componentId, revision: 1 }],
      migration_note: null,
    },
    origin: {
      proposal_id: messageId,
      chat_id: firstChatId,
      message_id: messageId,
      request_text: 'Продажи через Kafka, справочник ежедневно по расписанию',
      created_at: createdAt,
      decided_at: createdAt,
      actor_name: 'Архитектор',
    },
    requirements: [
      {
        id: requirementId,
        revision: version,
        code: 'R-02',
        category: 'functional',
        status: 'confirmed',
        original_text: source.quote,
        normalized_text: `Загружать справочник в ${version === 1 ? '06:00' : '06:05'} UTC`,
        evidence: [source],
        coverage: {
          complete: true,
          processed_fragments: 1,
          total_fragments: 1,
          subject_ids: [],
          warnings: [],
        },
      },
    ],
    rules: [],
    sources: [source],
    missing_links: [],
  };
}

export function memorySnapshot(version = 1): DecisionMemory {
  return {
    task_id: taskId,
    version,
    model_digest: 'b'.repeat(64),
    created_at: createdAt,
    decisions: [memoryEntry(version)],
    accepted_grounds: [{ id: decisionId, revision: version }],
  };
}
