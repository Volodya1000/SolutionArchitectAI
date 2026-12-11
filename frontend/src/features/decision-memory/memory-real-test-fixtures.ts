import { zDecisionMemoryDetail } from '../../shared/api/generated/zod.gen';

// Captured from the persisted historical decision used in the product review.
export const historicalDecisionFixture = zDecisionMemoryDetail.parse({
  task_id: 'e8ff6f10-28a5-4bed-a1a4-41ec4a4ecb3d',
  version: 3,
  model_digest: 'c762a6a1f3c1789d072b5bd8870843c26e268e32abbd75bb4bc868c24f0690b4',
  created_at: '2026-12-10T16:37:05.178026Z',
  entry: {
    decision: {
      id: 'cd70aeb3-db88-5ba7-ac63-a56448cec754',
      proposal:
        'Component [3f2d8957-c8bf-4fcf-9705-308f17bca8b4] is responsible for requirement [61b50827-64b4-493a-844a-4a09d3ffc5ee] revision 1: | R-02 | Получать полный справочник подразделений каждый день в 06:00; закончить обновление до 06:15. Справочник должен быть доступен до начала обработки продаж |\nПодтверждённая обязанность выбранного компонента: | R-02 | Получать полный справочник подразделений каждый день в 06:00; закончить обновление до 06:15. Справочник должен быть доступен до начала обработки продаж |',
      alternative:
        'Выделить отдельно развёртываемый внутренний компонент.\nПотребуются отдельное развёртывание и сопровождение; увеличится эксплуатационная нагрузка.\nИзменение ограничено внутренней ответственностью; внешние интерфейсы не добавляются.',
      provenance: {
        kind: 'ai',
        author: 'architecture-design',
        source_ids: ['eb0a9b98-d5a8-5e65-af31-faf13806f52d'],
        basis: [
          'Подтверждённая обязанность выбранного компонента: | R-02 | Получать полный справочник подразделений каждый день в 06:00; закончить обновление до 06:15. Справочник должен быть доступен до начала обработки продаж |',
          'context:640751ce39bb0b3ec6c76ad1c91b1782ae119609a0ed3df3a3344d1502d2c419',
        ],
        fragment: null,
        subject_refs: [
          {
            kind: 'object',
            id: '3f2d8957-c8bf-4fcf-9705-308f17bca8b4',
            revision: 1,
          },
          {
            kind: 'object',
            id: '56f8d2bf-9f48-4d3c-99f9-ba15587f7fec',
            revision: 1,
          },
        ],
        requirement_refs: [
          {
            id: '61b50827-64b4-493a-844a-4a09d3ffc5ee',
            revision: 1,
          },
        ],
        rule_refs: [],
        decision_refs: [],
      },
      approval: {
        status: 'not_requested',
        note: 'Human approval has not been requested',
        input_digest: null,
      },
      status: 'accepted',
      revision: 1,
      requirement_refs: [
        {
          id: '61b50827-64b4-493a-844a-4a09d3ffc5ee',
          revision: 1,
        },
      ],
      rule_refs: [],
      subject_refs: [
        {
          kind: 'object',
          id: '3f2d8957-c8bf-4fcf-9705-308f17bca8b4',
          revision: 1,
        },
      ],
      freshness: 'stale',
      migration_note: null,
    },
    display_title: 'Загрузчик справочника подразделений: R-02',
    rationale:
      'Подтверждённая обязанность выбранного компонента: | R-02 | Получать полный справочник подразделений каждый день в 06:00; закончить обновление до 06:15. Справочник должен быть доступен до начала обработки продаж |',
    origin: {
      proposal_id: 'f483bbff-60c9-41d1-b9ba-bddcbd9e59f0',
      chat_id: '9fb9ab8a-b10b-485b-be92-d8b1fe8549e0',
      message_id: 'f483bbff-60c9-41d1-b9ba-bddcbd9e59f0',
      request_text:
        'Назначить исполнителя R-02: полный справочник подразделений загружается каждый день в 06:00 и до 06:15, до обработки продаж. Обоснуй выбор отдельного загрузчика справочника и покажи альтернативу.',
      created_at: '2026-12-10T16:36:42.190519Z',
      decided_at: '2026-12-10T16:37:05.180572Z',
      actor_name: 'Локальный архитектор',
    },
    requirements: [
      {
        id: '61b50827-64b4-493a-844a-4a09d3ffc5ee',
        revision: 1,
        code: 'R-02',
        category: 'functional',
        original_text:
          '| R-02 | Получать полный справочник подразделений каждый день в 06:00; закончить обновление до 06:15. Справочник должен быть доступен до начала обработки продаж |',
        normalized_text:
          '| R-02 | Получать полный справочник подразделений каждый день в 06:00; закончить обновление до 06:15. Справочник должен быть доступен до начала обработки продаж |',
        status: 'needs_review',
        evidence: [
          {
            id: 'eb0a9b98-d5a8-5e65-af31-faf13806f52d',
            document_id: '71f087e1-f51f-42fb-a836-456405726e46',
            version_id: 'd9ec859f-ac0f-4494-8d1f-53b74df9f3bb',
            sha256: '34786046ebec96902274c41c49320ba055da26358f113b3c908f6812e4c69e60',
            path: 'reporting-system-R-02-input.md',
            section: 'Требование R-02 · исходный фрагмент частей I и II',
            alias: null,
            media_type: 'text/markdown',
            original_name: 'reporting-system-R-02-input.md',
            size_bytes: 984,
            fragment_id: '3be237ff-0857-5ade-976a-53c0b8dc04a2',
            locator: {
              kind: 'lines',
              start: 3,
              end: 3,
              section: 'Требование R-02 · исходный фрагмент частей I и II',
              path: '',
            },
            quote:
              '| R-02 | Получать полный справочник подразделений каждый день в 06:00; закончить обновление до 06:15. Справочник должен быть доступен до начала обработки продаж |',
            parser_version: 'documents-v1',
            parse_digest: 'f474fa16d1e499f6c8da20d1ae5c2cbb844031285fed54c71af6768dd63ed7c6',
            external_document_id: null,
            external_version_id: null,
            evidence_status: 'verified',
            evidence_reason: null,
          },
        ],
        coverage: {
          complete: true,
          total_fragments: 5,
          processed_fragments: 5,
          warnings: [],
          subject_ids: [],
        },
      },
    ],
    rules: [],
    sources: [
      {
        id: 'eb0a9b98-d5a8-5e65-af31-faf13806f52d',
        document_id: '71f087e1-f51f-42fb-a836-456405726e46',
        version_id: 'd9ec859f-ac0f-4494-8d1f-53b74df9f3bb',
        sha256: '34786046ebec96902274c41c49320ba055da26358f113b3c908f6812e4c69e60',
        path: 'reporting-system-R-02-input.md',
        section: 'Требование R-02 · исходный фрагмент частей I и II',
        alias: null,
        media_type: 'text/markdown',
        original_name: 'reporting-system-R-02-input.md',
        size_bytes: 984,
        fragment_id: '3be237ff-0857-5ade-976a-53c0b8dc04a2',
        locator: {
          kind: 'lines',
          start: 3,
          end: 3,
          section: 'Требование R-02 · исходный фрагмент частей I и II',
          path: '',
        },
        quote:
          '| R-02 | Получать полный справочник подразделений каждый день в 06:00; закончить обновление до 06:15. Справочник должен быть доступен до начала обработки продаж |',
        parser_version: 'documents-v1',
        parse_digest: 'f474fa16d1e499f6c8da20d1ae5c2cbb844031285fed54c71af6768dd63ed7c6',
        external_document_id: null,
        external_version_id: null,
        evidence_status: 'verified',
        evidence_reason: null,
      },
    ],
    missing_links: [],
    applicable: true,
  },
});
