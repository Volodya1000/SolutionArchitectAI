import type { ModelData } from '../../shared/api/resources/model-data';
import type { ModelView } from '../../shared/api/resources/diagrams';
import { fixtureId } from '../../shared/api/resources/test-network-fixtures';

export const dataViewId = fixtureId('data-view');
export const sourceId = fixtureId('reporting-source');
export const referenceId = fixtureId('reference-data');
export const firstFlowId = fixtureId('reference-flow');
export const secondFlowId = fixtureId('sales-flow');
export const sourceNode = fixtureId('source-node');
export const targetNode = fixtureId('target-node');
export const modelSource = { kind: 'draft' as const, version: 2, digest: 'a'.repeat(64) };
const department = { id: fixtureId('department-system'), name: 'Система учёта подразделений' };
const loader = { id: fixtureId('loader'), name: 'Сервис загрузки данных' };
const provenance = {
  kind: 'ai',
  author: 'Архитектурный агент',
  basis: [
    'Справочник передаётся ежедневно после готовности источника.',
    `context:${'c'.repeat(64)}`,
    `analysis:requirement:${referenceId}:2`,
  ],
  source_ids: [sourceId],
  requirement_refs: [],
  rule_refs: [],
  decision_refs: [],
  subject_refs: [],
};

export const modelData: ModelData = {
  task_id: fixtureId('data-task'),
  source: modelSource,
  revision_label: 'Черновик №2',
  model_digest: modelSource.digest,
  data_sets: [
    {
      id: referenceId,
      name: 'Справочник подразделений',
      revision: 1,
      owner: department,
      storage: null,
      platform: null,
      storage_description: 'Без постоянного хранения',
      composition: 'Код и наименование подразделения',
      classification: 'Внутренние данные',
      retention_period: 'До окончания загрузки',
      periodicity: 'Ежедневно',
      readiness: 'После готовности справочника',
      attributes: [
        { name: 'description', value: 'Идентификаторы, названия и иерархия подразделений' },
      ],
      provenance,
    },
  ],
  flows: [
    {
      id: firstFlowId,
      interaction_id: null,
      interface: null,
      name: 'Получение справочника',
      revision: 1,
      source: department,
      target: loader,
      data_sets: [{ id: referenceId, name: 'Справочник подразделений' }],
      access_mode: 'read',
      periodicity: 'Ежедневно в 06:00 UTC',
      transfer_window: 'Завершить до 06:15 UTC',
      readiness: 'Справочник готов к началу загрузки',
      attributes: [],
      provenance,
      usages: [
        {
          view_id: dataViewId,
          view_name: 'Потоки данных',
          instance_id: fixtureId('reference-edge'),
          label: 'Получение справочника',
        },
      ],
    },
    {
      id: secondFlowId,
      interaction_id: null,
      interface: null,
      name: 'Получение истории изменений',
      revision: 4,
      source: department,
      target: loader,
      data_sets: [{ id: referenceId, name: 'Справочник подразделений' }],
      access_mode: 'write',
      periodicity: 'По запросу архитектора',
      transfer_window: null,
      readiness: null,
      attributes: [],
      provenance,
      usages: [
        {
          view_id: dataViewId,
          view_name: 'Потоки данных',
          instance_id: fixtureId('sales-edge'),
          label: 'История изменений',
        },
      ],
    },
  ],
  diagram: {
    nodes: [
      { ...department, kind: 'system' },
      { ...loader, kind: 'component' },
    ],
    edges: [
      {
        id: firstFlowId,
        relationship_id: firstFlowId,
        source_id: department.id,
        target_id: loader.id,
        label: 'Получение справочника',
        data_ids: [referenceId],
        access_mode: 'read',
      },
      {
        id: secondFlowId,
        relationship_id: secondFlowId,
        source_id: department.id,
        target_id: loader.id,
        label: 'История изменений',
        data_ids: [referenceId],
        access_mode: 'write',
      },
    ],
    views: [{ id: dataViewId, name: 'Потоки данных' }],
  },
  sources: [
    {
      id: sourceId,
      quote: 'Справочник готов к 06:00 UTC.',
      locator: 'BRD · раздел I · версия 1',
      view_url: '/documents?version=source-v1',
    },
  ],
};

const endpoints = `data-entity-1="n_${sourceNode.replaceAll('-', '')}" data-entity-2="n_${targetNode.replaceAll('-', '')}"`;
export const dataSvg = `<svg xmlns="http://www.w3.org/2000/svg" width="900" height="300"><g class="entity"><rect x="10" y="10" width="210" height="60" fill="#b9e5ee"/><text x="15" y="40">Система учёта подразделений</text></g><g class="entity"><rect x="620" y="10" width="210" height="60" fill="#b9e5ee"/><text x="625" y="40">Сервис загрузки данных</text></g><g class="link" id="e_${fixtureId('reference-edge').replaceAll('-', '')}" ${endpoints}><path d="M220,50 L620,50" stroke="black"/><polygon points="620,50 610,45 610,55"/><text x="250" y="45">Получение справочника</text></g><g class="link" id="e_${fixtureId('sales-edge').replaceAll('-', '')}" ${endpoints}><path d="M220,180 L620,180" stroke="black"/><polygon points="620,180 610,175 610,185"/><text x="250" y="175">История изменений</text></g></svg>`;

export const dataModelView: ModelView = {
  requirements: [],
  source: modelSource,
  revision_label: 'Черновик №2',
  model_digest: modelSource.digest,
  svg: dataSvg,
  svg_digest: 'b'.repeat(64),
  objects: [department, loader].map((item) => ({
    object: {
      ...item,
      kind: 'component' as const,
      alias: null,
      revision: 1,
      owner_id: null,
      platform_id: null,
      storage_id: null,
      attributes: [],
      provenance,
      quality: { status: 'needs_review' as const, basis: 'Проверка не выполнена', check_ids: [] },
      approval: { status: 'not_requested' as const, note: 'Не запрошено' },
    },
    usages: [],
  })),
  references: [],
  projection: {
    view_id: dataViewId,
    view_name: 'Потоки данных',
    profile: 'light-v1',
    puml: '@startuml\n@enduml',
    nodes: [],
    edges: modelData.flows.map((flow, index) => ({
      marker: `E${index + 1}`,
      instance_id: flow.usages[0]!.instance_id,
      entity_id: flow.id,
      source_id: flow.source.id,
      target_id: flow.target.id,
      source_node_id: sourceNode,
      target_node_id: targetNode,
      kind: 'data_flow',
      name: flow.name,
      label: flow.name,
    })),
  },
};
