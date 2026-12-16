import type { BrdAddendum, AddendumBasis } from '../../../shared/api/resources/brd-addendums';
import type {
  Refinement,
  RefinementReview,
  RefinementEvent,
} from '../../../shared/api/resources/requirement-refinements';
import type { ProposalView } from '../../../shared/api/resources/proposals';
import { fixtureId, fixtureHash } from '../../../shared/api/resources/test-network-fixtures';
import { proposalFixture } from '../../../shared/api/resources/proposal-test-fixtures';

const versionId = fixtureId('version');
const requirementId = fixtureId('requirement');
const source = {
  file_id: fixtureId('file'),
  version_id: versionId,
  sha256: fixtureHash('brd'),
  locator: null,
  fragment_id: 'BRD-1',
  quote: 'Базовый срок — 90 дней.',
  status: 'verified' as const,
  reason: null,
};
const audit = {
  author: 'Архитектор',
  author_id: fixtureId('user'),
  created_at: '2026-12-14T09:00:00Z',
};
const run = fixtureId('run');
const question: AddendumBasis['question'] = {
  id: fixtureId('question'),
  revision: 2,
  text: 'Срок пилота?',
  status: 'answered',
  gap_key: 'pilot',
  basis: 'Нет условий',
  dependent_decision: 'Пилот',
  blocking: true,
  requirement_ids: [requirementId],
  sources: [source],
  mandatory_conflict: null,
  mandatory_conflict_resolved: false,
  previous_basis: null,
  previous_sources: [],
  requirement_basis_fingerprints: {},
  requirement_fingerprints: {},
  source_fingerprints: {},
};
const decision: AddendumBasis['decision'] = {
  ...audit,
  operation_id: fixtureId('answer'),
  decision_id: fixtureId('decision'),
  revision: 4,
  run_id: run,
  question_id: question.id,
  question_revision: 2,
  kind: 'answer',
  text: 'Пилот ограничен 45 днями.',
  basis: 'Проверка заказчика',
  requirement_ids: [requirementId],
  source_versions: [{ version_id: versionId, sha256: source.sha256 }],
  previous_revisions: [],
  resolution: 'pending',
  assumption: null,
  risk_id: null,
  resolution_reason: null,
  resolved_at: null,
  resolved_author: null,
  resolved_by: null,
};
const refinement: Refinement = {
  ...audit,
  id: fixtureId('approved'),
  task_id: proposalFixture.task_id,
  operation_id: fixtureId('approval'),
  chat_id: proposalFixture.chat_id,
  revision: 3,
  content: {
    text: 'Хранить рабочие данные до 45 дней.',
    conditions: 'Только пилот',
    scope: 'Рабочие данные',
    reason: 'Проверка заказчика',
    divergence: 'Срок сокращён',
    open_remainder: 'Резервные копии',
  },
  basis: {
    requirement_id: requirementId,
    previous_id: null,
    previous_text: source.quote,
    sources: [source],
    sources_current: true,
    analysis: {
      run_id: run,
      history_id: fixtureId('history'),
      cycle: 1,
      initialized: true,
      resume_pending: false,
      resume_version: 1,
      metadata: null,
      questions: [question],
      decisions: [
        decision,
        {
          ...decision,
          decision_id: fixtureId('old'),
          question_revision: 1,
          text: 'Старая редакция',
        },
      ],
      risks: [
        {
          id: fixtureId('risk'),
          revision: 1,
          decision_id: decision.decision_id,
          consequences: 'Ограничение ёмкости',
          mitigation: 'Сверить график',
          resolution_reason: null,
          status: 'open',
        },
      ],
      requirements: [],
      completed_cycles: [],
      conflict_assessments: [],
    },
  },
};
const event: RefinementEvent = {
  ...audit,
  operation_id: refinement.operation_id,
  version: 2,
  proposal_id: fixtureId('refinement-proposal'),
  origin: 'architect',
  status: 'accepted',
  model_name: null,
  basis: refinement.basis,
  content: refinement.content,
  receipt: refinement,
  reason: null,
  message_ids: [fixtureId('last')],
};

export const review: RefinementReview = {
  version: 2,
  current: false,
  events: [event],
  history: [event],
  basis: {
    ...refinement.basis,
    previous_id: refinement.id,
    previous_text: refinement.content.text,
  },
  last_message_id: fixtureId('last'),
};
export const addendum: BrdAddendum = {
  ...audit,
  id: fixtureId('addendum'),
  operation_id: fixtureId('save'),
  task_id: refinement.task_id,
  source_version_id: versionId,
  source_sha256: source.sha256,
  sha256: fixtureHash('addendum'),
  storage_key: 'addendum',
  size: 30,
  text: 'Точная редакция дополнения',
  basis: [],
  refinements: [{ refinement }],
};
export const discussionProposal: ProposalView = {
  ...proposalFixture,
  discussion: {
    refinement,
    source_versions: [{ version_id: versionId, sha256: source.sha256 }],
    decisions: [decision],
    addendum,
    selection: {
      refinement_id: refinement.id,
      revision: 3,
      requirement_id: requirementId,
      run_id: run,
      decisions: [{ decision_id: decision.decision_id, revision: 4 }],
      addendum_id: addendum.id,
      addendum_sha256: addendum.sha256,
    },
  },
};
