import { fixtureHash, fixtureId } from './test-network-fixtures';
import type { SketchView } from './sketches';

export const sketchFixture: SketchView = {
  sketch_id: fixtureId('sketch'),
  message_id: fixtureId('sketch-message'),
  task_id: fixtureId('task'),
  chat_id: fixtureId('chat'),
  parent_sketch_id: null,
  version: 1,
  source: { kind: 'draft', version: 7, digest: fixtureHash('base') },
  revision_label: `Черновик №7 · ${fixtureHash('base')}`,
  model_digest: fixtureHash('model'),
  kind: 'data_flow',
  instruction: 'Покажи загрузку справочника.',
  puml: '@startuml\nrectangle Источник\n@enduml',
  svg_digest: fixtureHash('svg'),
  created_at: '2026-12-11T12:00:00Z',
  graph: {
    kind: 'data_flow',
    title: 'Загрузка справочника',
    nodes: [
      {
        id: 'accounting',
        kind: 'system',
        label: 'Система учёта',
        description: 'Источник справочника.',
        existing_object_id: null,
        evidence: [{ ref: 'S1', quote: 'Справочник поступает из системы учёта.' }],
      },
      {
        id: 'loader',
        kind: 'component',
        label: 'Загрузчик',
        description: 'Получает полный справочник.',
        existing_object_id: fixtureId('loader'),
        evidence: [{ ref: 'S1', quote: 'Справочник поступает из системы учёта.' }],
      },
    ],
    edges: [
      {
        id: 'reference',
        source: 'accounting',
        target: 'loader',
        kind: 'flow',
        label: 'Справочник',
        data: 'Полный справочник',
        purpose: 'Подготовка загрузки продаж',
        frequency: 'Ежедневно',
        protocol: 'HTTPS',
        security: 'TLS',
        condition: 'Справочник готов до обработки продаж',
        evidence: [{ ref: 'S1', quote: 'Справочник поступает из системы учёта.' }],
      },
    ],
    sources: [
      {
        ref: 'S1',
        text: 'Справочник поступает из системы учёта.',
        pin: null,
        subject: { kind: 'requirement', id: fixtureId('requirement'), revision: 3 },
      },
    ],
    notes: ['Продажи ожидают готовности полного справочника.'],
  },
};

export const revisedSketchFixture: SketchView = {
  ...sketchFixture,
  sketch_id: fixtureId('sketch-child'),
  message_id: fixtureId('sketch-child-message'),
  parent_sketch_id: sketchFixture.sketch_id,
  version: 2,
  instruction: 'Добавь условие готовности полного справочника.',
  svg_digest: fixtureHash('child-svg'),
  graph: { ...sketchFixture.graph, title: 'Загрузка после готовности справочника' },
};
