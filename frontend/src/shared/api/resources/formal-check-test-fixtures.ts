import type {
  CheckEvidenceSource,
  CheckJournal,
  CheckRow,
  CheckRun,
  ManualCoverage,
  RiskVerification,
} from './formal-checks';
import type { DiscussionBinding } from './discussions';
import { fixtureId } from './test-network-fixtures';

export const formalTaskId = fixtureId('formal-task');
export const formalSource = { kind: 'draft' as const, version: 2, digest: 'a'.repeat(64) };
export const nextFormalSource = { kind: 'draft' as const, version: 3, digest: 'b'.repeat(64) };
export const formalRunId = fixtureId('formal-run');
export const formalViewId = fixtureId('formal-view');
export const formalRequirementId = fixtureId('formal-requirement');
export const manualRequirementId = fixtureId('manual-requirement');
export const formalCallId = fixtureId('formal-call');
export const coverageFlowId = fixtureId('coverage-flow');
const sourceId = fixtureId('formal-source');
const uploadedVersionId = fixtureId('formal-document-version');
const createdAt = '2026-12-11T14:00:00Z';

export const formalEvidence: CheckEvidenceSource = {
  source: {
    id: sourceId,
    quote: 'Вызов справочника использует HTTPS. При отсутствии продаж возвращается пустая сводка.',
    locator: 'Учебный BRD · строки 4–5',
    view_url: `/documents?version=${uploadedVersionId}`,
  },
  pin: {
    id: sourceId,
    document_id: fixtureId('formal-document'),
    version_id: uploadedVersionId,
    sha256: 'c'.repeat(64),
    path: 'учебный-brd.md',
    section: 'Требования',
    alias: null,
    media_type: 'text/markdown',
    original_name: 'учебный-brd.md',
    size_bytes: 400,
    fragment_id: fixtureId('formal-fragment'),
    locator: { kind: 'lines', start: 4, end: 5, section: 'Требования', path: '' },
    quote: 'Вызов справочника использует HTTPS. При отсутствии продаж возвращается пустая сводка.',
    parser_version: 'documents-v1',
    parse_digest: 'd'.repeat(64),
    external_document_id: null,
    external_version_id: null,
    evidence_status: 'verified',
    evidence_reason: null,
  },
};

export const protocolEvidence: CheckEvidenceSource = {
  source: {
    id: fixtureId('protocol-source'),
    quote:
      'Синтетический инженерный протокол: в учебном стенде измерено время запроса 75 мс. Не является замером реального продукта.',
    locator: 'Учебный протокол · строка 2',
    view_url: `/documents?version=${fixtureId('protocol-version')}`,
  },
  pin: {
    ...formalEvidence.pin,
    id: fixtureId('protocol-source'),
    document_id: fixtureId('protocol-document'),
    version_id: fixtureId('protocol-version'),
    sha256: 'e'.repeat(64),
    original_name: 'учебный-протокол.md',
    path: 'учебный-протокол.md',
    fragment_id: fixtureId('protocol-fragment'),
    locator: { kind: 'lines', start: 2, end: 2, section: 'Инженерный сценарий', path: '' },
    quote:
      'Синтетический инженерный протокол: в учебном стенде измерено время запроса 75 мс. Не является замером реального продукта.',
  },
};

export const coverageSubject = {
  kind: 'relationship' as const,
  id: coverageFlowId,
  revision: 4,
  name: 'Получение сводки за выбранную дату',
  model_href: `/model?${new URLSearchParams({ snapshot: JSON.stringify(formalSource), view: formalViewId, relation: coverageFlowId, section: 'data', tab: 'matrix' }).toString()}`,
};
const callSubject = {
  kind: 'relationship' as const,
  id: formalCallId,
  revision: 2,
  name: 'Вызов справочника',
  model_href: `/model?${new URLSearchParams({ snapshot: JSON.stringify(formalSource), view: formalViewId, interaction: formalCallId, section: 'interactions', tab: 'matrix' }).toString()}`,
};
const blockedFix = {
  eligible: false,
  blocked_reason: 'Для этой проверки отдельное исправление не требуется.',
  source: formalSource,
  requirement: null,
  view_id: null,
  design_scope: null,
  subject_id: null,
};

export const protocolCheck: CheckRow = {
  id: fixtureId('protocol-check'),
  run_id: formalRunId,
  category: 'declared_rule',
  title: 'Защищённый протокол вызова справочника',
  outcome: 'violation',
  basis: 'SEC-01 требует HTTPS для вызова справочника.',
  details: 'У вызова справочника указан HTTP вместо обязательного HTTPS.',
  subjects: [callSubject],
  requirement: { id: formalRequirementId, revision: 3 },
  rule: { id: fixtureId('security-rule'), revision: 1 },
  sources: [formalEvidence.source],
  source_pins: [formalEvidence.pin],
  checker_id: 'declared_rule',
  checker_version: '1',
  evaluated_source: formalSource,
  input_digest: 'f'.repeat(64),
  freshness: 'current',
  blocking: true,
  declaration: {
    kind: 'attribute_equals',
    subject: { kind: 'relationship', id: formalCallId },
    attribute: 'protocol',
    value: 'HTTPS',
  },
  fix_context: {
    eligible: true,
    blocked_reason: null,
    source: formalSource,
    requirement: { id: formalRequirementId, revision: 3 },
    view_id: formalViewId,
    design_scope: 'interactions',
    subject_id: formalCallId,
  },
};

export const formalRows: CheckRow[] = [
  {
    ...protocolCheck,
    id: fixtureId('structure-check'),
    category: 'structure',
    title: 'Уникальность объектов и существование ссылок',
    outcome: 'passed',
    basis: 'Структурные инварианты модели.',
    details: 'Повторных ID и отсутствующих ссылок нет.',
    subjects: [],
    requirement: null,
    rule: null,
    blocking: false,
    declaration: null,
    fix_context: blockedFix,
  },
  protocolCheck,
  {
    ...protocolCheck,
    id: fixtureId('not-applicable-check'),
    category: 'topology',
    title: 'Граничная роль получателя данных',
    outcome: 'not_applicable',
    basis: 'Для явно объявленного получателя выходящий поток не требуется.',
    details: 'Граничная роль разрешена.',
    requirement: null,
    rule: null,
    blocking: false,
    declaration: null,
    fix_context: blockedFix,
  },
  {
    ...protocolCheck,
    id: fixtureId('manual-check'),
    category: 'requirement',
    title: 'Выбор даты и пустая сводка',
    outcome: 'not_checked',
    basis: 'Требование не имеет машиночитаемого предиката.',
    details: 'Нужна ручная верификация конкретных объектов или связей.',
    subjects: [coverageSubject],
    requirement: { id: manualRequirementId, revision: 2 },
    rule: null,
    declaration: null,
    fix_context: blockedFix,
  },
];

export const formalRun: CheckRun = {
  id: formalRunId,
  task_id: formalTaskId,
  source: formalSource,
  model_digest: formalSource.digest,
  trigger: 'explicit',
  status: 'completed',
  checker_version: 'formal-v1',
  actor_id: fixtureId('formal-actor'),
  actor_name: 'Архитектор задачи',
  created_at: createdAt,
  completed_at: '2026-12-11T14:00:01Z',
  results: formalRows,
  error_code: null,
};

export const formalJournal: CheckJournal = {
  run_required: false,
  task_id: formalTaskId,
  source: formalSource,
  model_digest: formalSource.digest,
  revision_label: 'Черновик №2 · aaaaaaaaaaaa',
  is_current_snapshot: true,
  latest_run: formalRun,
  selected_run: null,
  results: formalRows,
  manual_coverage: [],
  risk_verifications: [],
  requirements: [
    {
      id: manualRequirementId,
      revision: 2,
      code: 'R-04',
      text: 'Запрос даты в допустимом окне возвращает пустую сводку при отсутствии продаж.',
      sources: [formalEvidence.source],
      coverage_status: 'needs_manual',
    },
  ],
  risks: [
    {
      id: fixtureId('performance-risk'),
      decision_id: fixtureId('performance-decision'),
      analysis_run_id: fixtureId('performance-analysis'),
      cycle: 1,
      analysis_digest: '1'.repeat(64),
      status: 'open',
      consequences: 'Время запроса может превысить 100 мс: фактический замер пока отсутствует.',
      mitigation: 'Провести замер и приложить протокол.',
      resolution_reason: null,
    },
  ],
  available_evidence_sources: [formalEvidence],
  available_subjects: [
    callSubject,
    coverageSubject,
    {
      kind: 'object',
      id: fixtureId('query-component'),
      revision: 3,
      name: 'Сервис запросов к готовой отчётности',
      model_href: null,
    },
  ],
  summary: {
    passed: 1,
    violations: 1,
    not_applicable: 1,
    not_checked: 1,
    stale: 0,
    needs_manual: 1,
    blocking: 2,
  },
  semantic_review: 'not_checked',
};

export const manualCoverage: ManualCoverage = {
  id: fixtureId('manual-record'),
  operation_id: fixtureId('manual-operation'),
  task_id: formalTaskId,
  requirement: { id: manualRequirementId, revision: 2 },
  subjects: [coverageSubject],
  basis: 'По учебному сценарию поток покрывает выбор даты и пустую сводку.',
  sources: [formalEvidence.source],
  source_pins: [formalEvidence.pin],
  actor_id: fixtureId('manual-actor'),
  actor_name: 'Архитектор ручной проверки',
  created_at: createdAt,
  evaluated_source: formalSource,
  input_digest: '2'.repeat(64),
  freshness: 'current',
  assumption_decision_id: null,
  status: 'human_confirmed',
};
const risk = formalJournal.risks[0]!;
export const riskVerification: RiskVerification = {
  id: fixtureId('risk-verification'),
  operation_id: fixtureId('risk-operation'),
  task_id: formalTaskId,
  risk: {
    id: risk.id,
    decision_id: risk.decision_id,
    analysis_run_id: risk.analysis_run_id,
    cycle: risk.cycle,
    analysis_digest: risk.analysis_digest,
  },
  status: 'human_verified',
  evidence: {
    subjects: [coverageSubject],
    basis: 'Учебный протокол содержит независимый синтетический замер.',
    sources: [protocolEvidence.source],
    source_pins: [protocolEvidence.pin],
    actor_id: fixtureId('verification-actor'),
    actor_name: 'Архитектор проверки допущения',
    created_at: createdAt,
    evaluated_source: formalSource,
    input_digest: '3'.repeat(64),
    freshness: 'current',
  },
};

export const formalDiscussion: DiscussionBinding = {
  chat_id: fixtureId('check-chat'),
  kind: 'architecture_check',
  title: protocolCheck.title,
  analysis_id: null,
  requirement_id: null,
  version_id: null,
  fragment_id: null,
  version_ids: [uploadedVersionId],
  history_id: null,
  backlink: `/checks?${new URLSearchParams({ snapshot: JSON.stringify(formalSource), checkRun: formalRunId, check: protocolCheck.id }).toString()}`,
  decision_id: null,
  draft_version: 2,
  model_source: null,
  model_subject_id: null,
  model_view_id: null,
  model_design_scope: null,
  architecture_check: {
    run_id: formalRunId,
    source: formalSource,
    model_digest: formalSource.digest,
    check: protocolCheck,
  },
};
