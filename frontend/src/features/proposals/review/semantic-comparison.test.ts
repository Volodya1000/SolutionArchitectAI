import { expect, it } from 'vitest';
import type { ProposalView } from '../../../shared/api/resources/proposals';
import { compareDecisions, compareDesign } from './semantic-comparison';

type Review = NonNullable<ProposalView['first_design']>;
type Prior = NonNullable<Extract<ProposalView['requirement'], { digest: string }>['previous']>;
const source = { key: 'source', name: 'Экран', purpose: 'Показ', refs: ['R1'] };
const target = { ...source, key: 'target', name: 'Каталог', purpose: 'Поиск' };
const data = { ...source, key: 'dataset', name: 'Показания', purpose: 'Ответ' };
const call = {
  ...source,
  key: 'read',
  name: 'Чтение',
  purpose: 'Проверка',
  caller: 'source',
  target: 'target',
};
const flow = {
  ...source,
  key: 'returned',
  name: 'Передача',
  purpose: 'Проверка',
  source: 'target',
  target: 'source',
  access: 'read' as const,
  call: call.key,
  data: [data.key],
};
const blank = { contract: [], data: [], source: null, target: null, purpose: 'Проверка' };
const transport = {
  endpoint: 'GET /v1',
  protocol: 'HTTPS',
  port: '443',
  security: 'TLS',
  mode: 'Синхронный',
};
const earlier = {
  ...blank,
  name: call.name,
  kind: 'interaction',
  source: 'Экран',
  target: 'Каталог',
  contract: ['GET /v1', 'HTTPS', '443', 'TLS', 'Синхронный'],
  transport,
};
const returned = {
  ...blank,
  name: flow.name,
  kind: 'data_flow',
  source: 'Каталог',
  target: 'Экран',
  data: ['Показания'],
  call: 'Чтение',
  access: 'read',
};
const prior: Prior = {
  source: 'draft',
  replaces_draft: true,
  instruction: 'Сравнить',
  objects: [
    { ...blank, kind: 'system', name: 'Просмотр', purpose: 'Система' },
    { ...blank, kind: 'component', name: 'Экран', purpose: 'Показ' },
    { ...blank, kind: 'system', name: 'Каталог', purpose: 'Поиск' },
    {
      ...blank,
      kind: 'data',
      name: 'Показания',
      purpose: 'Ответ',
      owner: 'Каталог',
      storage: 'Каталог',
    },
  ],
  links: [earlier, returned],
  decisions: ['Обоснование'],
  alternatives: ['Другой вариант Итог'],
};
const connection = { ...transport, port: 443, call_key: call.key, quote: 'Цитата', ref: 'R1' };
const review: Review = {
  author_id: 'test',
  selection: null,
  edited: [],
  connections: [connection],
  design: {
    tag: 'propose_initial_architecture',
    system: { ...source, key: 'boundary', name: 'Просмотр', purpose: 'Система' },
    participants: [
      { ...source, kind: 'component', origin: 'proposed_new', existence_quote: null },
      { ...target, kind: 'external', origin: 'documented_existing', existence_quote: 'Каталог' },
    ],
    datasets: [{ ...data, owner: 'target', storage: 'target' }],
    calls: [call],
    flows: [flow],
    assumptions: [],
    constraints: [],
    unknowns: [],
    exclusions: 'Нет',
    rationale: 'Обоснование',
    alternative: 'Другой вариант',
    consequences: 'Итог',
  },
};

it('matches new identifiers and named or historical contracts without inventing changes', () => {
  expect(compareDesign(prior, review)).toEqual([]);
  expect(
    compareDesign({ ...prior, links: [{ ...earlier, transport: null }, returned] }, review),
  ).toEqual([]);
  expect(compareDecisions(prior, review)).toEqual([]);
});
it('distinguishes omitted fields from a value reassigned to another property', () => {
  const previous = {
    ...earlier,
    contract: ['GET /v1', 'HTTPS', '443', 'TLS'],
    transport: { ...transport, mode: null },
  };
  const next = { ...review, connections: [{ ...connection, security: null, mode: 'TLS' }] };
  const changes = compareDesign({ ...prior, links: [previous, returned] }, next);
  expect(changes).toHaveLength(1);
  expect(changes[0]?.before).toContain('Защита и доступ — TLS');
  expect(changes[0]?.after).toContain('Режим вызова — TLS');
});
it('shows a port change against the correct directional pair', () => {
  const changes = compareDesign(prior, { ...review, connections: [{ ...connection, port: 8443 }] });
  expect(changes).toHaveLength(1);
  expect(changes[0]?.before).toMatch(/Экран → Каталог.*Порт — 443/u);
  expect(changes[0]?.after).toMatch(/Экран → Каталог.*Порт — 8443/u);
});
it('surfaces changes of owner, storage, call linkage and read mode', () => {
  const updated = {
    ...review.design,
    datasets: [{ ...data, owner: 'source', storage: null }],
    flows: [{ ...flow, call: null, access: 'not_applicable' as const }],
  };
  const changes = compareDesign(prior, { ...review, design: updated });
  expect(changes).toEqual([
    {
      before: 'Показания — Ответ · Владелец — Каталог · Хранение — Каталог',
      after: 'Показания — Ответ · Владелец — Экран',
    },
    {
      before: 'Поток · Каталог → Экран · Передача · Показания · Вызов — Чтение · Чтение · Проверка',
      after: 'Поток · Каталог → Экран · Передача · Показания · Проверка',
    },
  ]);
});
it('keeps a change of direction as removal and addition even under an identical name', () => {
  const updated = {
    ...review.design,
    calls: [{ ...call, caller: target.key, target: source.key }],
  };
  const changes = compareDesign(prior, { ...review, design: updated });
  expect(changes).toHaveLength(2);
  expect(changes[0]?.before).toContain('Вызов · Экран → Каталог');
  expect(changes[0]?.after).toBeUndefined();
  expect(changes[1]?.after).toContain('Вызов · Каталог → Экран');
  expect(changes[1]?.before).toBeUndefined();
});
it('shows a changed alternative even when the solution is unchanged', () => {
  expect(
    compareDecisions(prior, { ...review, design: { ...review.design, alternative: 'Без кэша' } }),
  ).toEqual([
    {
      before: 'Обоснование\nДругой вариант Итог',
      after: 'Обоснование\nБез кэша Итог',
    },
  ]);
});
