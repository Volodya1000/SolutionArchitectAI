import type { ModelInteractions } from '../../shared/api/resources/model-interactions';
import type { ModelView } from '../../shared/api/resources/diagrams';
import { fixtureId } from '../../shared/api/resources/test-network-fixtures';
import {
  dataModelView,
  dataViewId,
  modelData,
  modelSource,
  sourceNode,
  targetNode,
} from './model-data-test-fixtures';

export const interactionViewId = fixtureId('interaction-view');
export const interactionId = fixtureId('directory-call');
export const secondInteractionId = fixtureId('history-call');
export const interfaceId = fixtureId('directory-interface');
const provenance = modelData.flows[0]!.provenance;
const department = modelData.flows[0]!.source;
const loader = modelData.flows[0]!.target;
const directoryInterface = {
  id: interfaceId,
  name: 'API справочника подразделений',
  revision: 2,
  owner: department,
  protocol: 'HTTPS',
  port: '443',
  security: 'TLS 1.3 · сервисная учётная запись',
  attributes: [],
  provenance,
};

export const linkedModelData = {
  ...modelData,
  flows: modelData.flows.map((flow, index) => ({
    ...flow,
    interaction_id: index === 0 ? interactionId : secondInteractionId,
    interface: { id: interfaceId, name: directoryInterface.name },
  })),
};

export const modelInteractions: ModelInteractions = {
  task_id: modelData.task_id,
  source: modelSource,
  revision_label: 'Черновик №2',
  model_digest: modelSource.digest,
  systems: [
    { ...department, kind: 'system', revision: 1, owner: null, attributes: [], provenance },
    { ...loader, kind: 'component', revision: 1, owner: null, attributes: [], provenance },
  ],
  interfaces: [directoryInterface],
  interactions: [
    {
      id: interactionId,
      name: 'Запрос справочника',
      revision: 2,
      initiator: loader,
      receiver: department,
      interface: directoryInterface,
      protocol: 'HTTPS',
      port: '443',
      security: directoryInterface.security,
      mode: 'Синхронный запрос',
      attributes: [{ name: 'purpose', value: 'Обновить состав подразделений' }],
      provenance,
      flows: [linkedModelData.flows[0]!],
      usages: [
        {
          view_id: interactionViewId,
          view_name: 'Взаимодействия',
          instance_id: fixtureId('directory-call-edge'),
          label: 'Запрос справочника',
        },
      ],
    },
    {
      id: secondInteractionId,
      name: 'Запрос истории изменений',
      revision: 1,
      initiator: loader,
      receiver: department,
      interface: directoryInterface,
      protocol: 'HTTPS',
      port: '443',
      security: directoryInterface.security,
      mode: 'По запросу',
      attributes: [],
      provenance,
      flows: [linkedModelData.flows[1]!],
      usages: [
        {
          view_id: interactionViewId,
          view_name: 'Взаимодействия',
          instance_id: fixtureId('history-call-edge'),
          label: 'Запрос истории изменений',
        },
      ],
    },
  ],
  diagram: {
    nodes: [
      { ...loader, kind: 'component' },
      { ...department, kind: 'system' },
    ],
    edges: [
      {
        id: interactionId,
        relationship_id: interactionId,
        source_id: loader.id,
        target_id: department.id,
        label: 'Запрос справочника',
        interface_id: interfaceId,
        flow_ids: [linkedModelData.flows[0]!.id],
      },
      {
        id: secondInteractionId,
        relationship_id: secondInteractionId,
        source_id: loader.id,
        target_id: department.id,
        label: 'Запрос истории изменений',
        interface_id: interfaceId,
        flow_ids: [linkedModelData.flows[1]!.id],
      },
    ],
    views: [{ id: interactionViewId, name: 'Взаимодействия' }],
  },
  sources: modelData.sources,
};

const endpoints = `data-entity-1="n_${targetNode.replaceAll('-', '')}" data-entity-2="n_${sourceNode.replaceAll('-', '')}"`;
export const interactionSvg = `<svg xmlns="http://www.w3.org/2000/svg" width="900" height="300"><g class="entity"><rect x="10" y="10" width="210" height="60" fill="#b9e5ee"/><text x="15" y="40">Сервис загрузки данных</text></g><g class="entity"><rect x="620" y="10" width="260" height="60" fill="#b9e5ee"/><text x="625" y="40">Система учёта подразделений</text></g><g class="link" id="e_${fixtureId('directory-call-edge').replaceAll('-', '')}" ${endpoints}><path d="M220,50 L620,50" stroke="black"/><polygon points="620,50 610,45 610,55"/><text x="250" y="45">Запрос справочника · HTTPS/443</text></g><g class="link" id="e_${fixtureId('history-call-edge').replaceAll('-', '')}" ${endpoints}><path d="M220,180 L620,180" stroke="black"/><polygon points="620,180 610,175 610,185"/><text x="250" y="175">Запрос истории изменений</text></g></svg>`;

export const interactionModelView: ModelView = {
  ...dataModelView,
  svg: interactionSvg,
  projection: {
    ...dataModelView.projection,
    view_id: interactionViewId,
    view_name: 'Взаимодействия',
    edges: modelInteractions.interactions.map((row, index) => ({
      marker: `E${index + 1}`,
      instance_id: row.usages[0]!.instance_id,
      entity_id: row.id,
      source_id: row.initiator.id,
      target_id: row.receiver.id,
      source_node_id: targetNode,
      target_node_id: sourceNode,
      kind: 'interaction',
      name: row.name,
      label: row.name,
    })),
  },
};

export const modelViews = [
  { id: dataViewId, name: 'Потоки данных' },
  { id: interactionViewId, name: 'Взаимодействия' },
];
