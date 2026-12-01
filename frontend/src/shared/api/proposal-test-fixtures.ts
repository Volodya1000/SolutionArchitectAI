import { fixtureHash, fixtureId } from './test-network-fixtures';
import type { ProposalChoices, ProposalView } from './proposals';

export const proposalChoicesFixture: ProposalChoices = {
  base_version: 7,
  base_digest: fixtureHash('base'),
  base_head: 'a'.repeat(40),
  observed_head: 'a'.repeat(40),
  requirements: [
    {
      id: fixtureId('requirement'),
      revision: 3,
      code: 'R-01',
      title: 'Дневная загрузка продаж',
      text: 'Загрузить продажи за минуту в штатном режиме.',
      sources: [
        { id: fixtureId('source'), quote: 'Загрузка завершается за минуту.', locator: 'BRD § 2' },
      ],
      blockers: [],
    },
  ],
  views: [{ id: fixtureId('view'), name: 'Компоненты отчётности' }],
};

export const proposalFixture: ProposalView = {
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
  observed_head: 'a'.repeat(40),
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
};
