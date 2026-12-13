import { fixtureHash, fixtureId } from './test-network-fixtures';
import type { ProposalChoices, ProposalProgress, ProposalReceipt, ProposalView } from './proposals';

export const proposalChoicesFixture: ProposalChoices = {
  base_version: 7,
  base_digest: fixtureHash('base'),
  base_head: 'a'.repeat(40),
  observed_head: 'b'.repeat(40),
  requirements: [
    {
      id: fixtureId('requirement'),
      revision: 3,
      code: 'R-01',
      title: 'Дневная загрузка продаж',
      text: 'Загрузить продажи за минуту в штатном режиме.',
      sources: [
        {
          id: fixtureId('source'),
          quote: 'Загрузка завершается за минуту.',
          locator: 'BRD § 2',
          view_url: null,
        },
      ],
      blockers: [],
    },
  ],
  views: [{ id: fixtureId('view'), name: 'Компоненты отчётности' }],
};

export const proposalFixture: ProposalView & {
  requirement: ProposalChoices['requirements'][number];
} = {
  design_scope: 'component_responsibility',
  data_subject_id: null,
  interaction_subject_id: null,
  source_sketch_id: null,
  applicability_review_available: false,
  proposal_id: fixtureId('proposal'),
  message_id: fixtureId('proposal'),
  task_id: fixtureId('task'),
  chat_id: fixtureId('chat'),
  parent_proposal_id: null,
  request_text: 'Кому поручить дневную загрузку продаж?',
  status: 'ready',
  base_version: 7,
  base_digest: fixtureHash('base'),
  base_head: 'a'.repeat(40),
  observed_head: 'b'.repeat(40),
  input_digest: fixtureHash('input'),
  candidate_digest: fixtureHash('candidate'),
  review_digest: fixtureHash('review'),
  requirement: proposalChoicesFixture.requirements[0]!,
  view_id: fixtureId('view'),
  rationale: 'Поручить загрузку существующему загрузчику, чтобы отделить её от запросов.',
  alternative: 'Отдельный обработчик изолирует сбои, но требует дополнительного сопровождения.',
  question: null,
  diff: [
    { path: 'Решение / responsibility', before: null, after: 'Загрузчик отвечает за R-01.' },
    { path: 'Вид / nodes', before: 'Сервис запросов', after: 'Сервис запросов\nЗагрузчик' },
  ],
  diagnostics: ['Проверены каталог и обязательное правило ARCH-02.'],
  affected_ids: [fixtureId('loader')],
  affected_views: [fixtureId('view')],
  author_name: 'Архитектор демо',
  created_at: '2026-12-01T12:00:00Z',
  reason: null,
  feedback: null,
  accepted_version: null,
  accepted_digest: null,
  actions: ['reject', 'revise'],
  evidence: [],
  coverage: [],
  model_profile: '',
  unknown_conditions: [],
  gap: null,
  dependent_decision: null,
  decision_actor_id: null,
  decision_actor_name: null,
  decided_at: null,
  stale_base: null,
};

export function proposalReceiptFixture(overrides: Partial<ProposalReceipt> = {}): ProposalReceipt {
  return {
    proposal_id: proposalFixture.proposal_id,
    chat_id: proposalFixture.chat_id,
    parent_proposal_id: proposalFixture.parent_proposal_id,
    status: proposalFixture.status,
    ...overrides,
  };
}

export function proposalProgressFixture(
  status: ProposalView['status'] = proposalFixture.status,
): ProposalProgress {
  return {
    proposal_id: proposalFixture.proposal_id,
    chat_id: proposalFixture.chat_id,
    status,
    base_version: proposalFixture.base_version,
    actions: status === 'running' ? ['cancel'] : [],
  };
}
