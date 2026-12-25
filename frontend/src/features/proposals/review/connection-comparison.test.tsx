import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import userEvent from '@testing-library/user-event';
import { FirstComposition } from './first-composition';
import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { expect, it } from 'vitest';
import { proposalFixture } from '../../../shared/api/resources/proposal-test-fixtures';
import { fixtureHash, fixtureId } from '../../../shared/api/resources/test-network-fixtures';
import type { ProposalView } from '../../../shared/api/resources/proposals';
import { DecisionSummary } from './dialogue-summary';

type Review = NonNullable<ProposalView['first_design']>;
type Prior = NonNullable<Extract<ProposalView['requirement'], { digest: string }>['previous']>;
const display = 'Экран посетителя';
const service = 'Сервис расписания';
const catalog = 'Каталог музея';
const first = display + ' → ' + service;
const second = service + ' → ' + catalog;
const security = 'Без авторизации';
const tls = 'TLS 1.3, без авторизации';
const endpoint = 'GET /halls/17/hours';
const common = { purpose: 'Узнать часы работы', refs: ['R1'] };
const transport = { endpoint, protocol: 'HTTPS', mode: 'Синхронный', security, port: '443' };
const call = {
  ...common,
  key: 'screen_call',
  name: 'Показать расписание',
  caller: 'display',
  target: 'service',
};
const read = {
  ...call,
  key: 'catalog_call',
  name: 'Чтение каталога',
  caller: 'service',
  target: 'catalog',
};
const connection = { ...transport, call_key: call.key, ref: 'R1', quote: 'Порт 8443', port: 8443 };
const saved = { ...connection, call_key: read.key, quote: 'Порт 443', port: 443 };
const review: Review = {
  author_id: fixtureId('actor'),
  selection: null,
  edited: [],
  connections: [connection, saved],
  design: {
    tag: 'propose_initial_architecture',
    system: { ...common, key: 'system', name: 'Расписание музея' },
    participants: [
      {
        ...common,
        key: 'display',
        name: display,
        kind: 'component',
        origin: 'proposed_new',
        existence_quote: null,
      },
      {
        ...common,
        key: 'service',
        name: service,
        kind: 'component',
        origin: 'proposed_new',
        existence_quote: null,
      },
      {
        ...common,
        key: 'catalog',
        name: catalog,
        kind: 'external',
        origin: 'documented_existing',
        existence_quote: catalog,
      },
    ],
    datasets: [],
    calls: [call, read],
    flows: [],
    assumptions: [],
    constraints: [],
    unknowns: [],
    exclusions: 'Нет',
    rationale: 'Сверять время',
    alternative: 'Пересылка',
    consequences: 'Задержка',
  },
};
const priorLink = {
  name: call.name,
  kind: 'interaction',
  purpose: call.purpose,
  source: display,
  target: service,
  contract: [],
  data: [],
  transport,
};
const editedLink = {
  ...priorLink,
  name: read.name,
  source: service,
  target: catalog,
  transport: { ...transport, security: tls },
};
const previous: Prior = {
  source: 'draft',
  replaces_draft: true,
  instruction: 'Сохранённая архитектура',
  objects: [],
  links: [priorLink, editedLink],
  decisions: [],
};
const requirement = {
  run_id: fixtureId('run'),
  cycle: 1,
  resume_version: 1,
  digest: fixtureHash('basis'),
  namespace: fixtureId('analysis'),
  title: 'Анализ v2',
  previous,
};

function before(
  collection: string,
  id: string,
  kind: string,
  name: string,
  manual = false,
  attributes = {},
) {
  const record = {
    id: fixtureId(id),
    name,
    kind,
    provenance: { kind: manual ? 'manual' : 'ai', author: fixtureId('author') },
    ...attributes,
  };
  return { path: collection + '/' + record.id, before: JSON.stringify(record), after: null };
}
const edited = before('relationships', 'second', 'interaction', read.name, false, {
  source_id: fixtureId('service'),
  target_id: fixtureId('catalog'),
  semantics: { interface_id: fixtureId('catalog-interface') },
});
const diff = [
  before('objects', 'service', 'component', service),
  before('objects', 'catalog', 'system', catalog),
  before('objects', 'display', 'component', display),
  before('objects', 'screen-interface', 'interface', endpoint),
  before('objects', 'catalog-interface', 'interface', endpoint, true),
  edited,
  before('relationships', 'first', 'interaction', call.name, false, {
    source_id: fixtureId('display'),
    target_id: fixtureId('service'),
    semantics: { interface_id: fixtureId('screen-interface') },
  }),
];
const proposal: ProposalView = {
  ...proposalFixture,
  design_scope: 'initial_architecture',
  requirement,
  first_design: review,
  diff,
  actions: ['accept', 'reject', 'revise'],
};
function renderSummary(p: ProposalView) {
  render(
    <MemoryRouter>
      <DecisionSummary proposal={p}>
        {p.actions.includes('accept') && <button>Принять в черновик</button>}
      </DecisionSummary>
    </MemoryRouter>,
  );
  return screen.getByRole('region', { name: 'Настройки соединений' });
}
it('shows a conflicting manual setting before acceptance and keeps equal endpoints on separate directed calls', () => {
  const section = renderSummary(proposal);
  const accept = screen.getByRole('button', { name: 'Принять в черновик' });
  expect(section.compareDocumentPosition(accept) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(section).toHaveTextContent(/принятие заменит.*редакц.*№7/iu);
  const route = within(section).getByRole('group', { name: first });
  expect(route).toHaveTextContent('Порт 443 → 8443');
  expect(route).not.toHaveTextContent(/вручную|TLS/u);
  const manual = within(section).getByRole('group', { name: second });
  expect(manual).toHaveTextContent('Правили вручную');
  expect(manual).toHaveTextContent('Порт 443 без изменений');
  expect(manual).toHaveTextContent('Защита и доступ TLS 1.3, без авторизации → Без авторизации');
  expect(manual).not.toHaveTextContent('8443');
  expect(section).not.toHaveTextContent(fixtureId('author'));
});

it('compares a correction against the stored draft, not just the previous proposal that dropped TLS', () => {
  const section = renderSummary({
    ...proposal,
    requirement: {
      ...requirement,
      previous: {
        ...previous,
        source: 'proposal',
        links: [priorLink, { ...editedLink, transport }],
      },
      replaced_draft: previous,
    },
  });
  expect(within(section).getByRole('group', { name: second })).toHaveTextContent(tls);
});

it('reports a removed setting and never pairs it with the reversed call', () => {
  const changed = {
    ...review,
    design: {
      ...review.design,
      calls: [call, { ...read, caller: read.target, target: read.caller }],
    },
  };
  const section = renderSummary({ ...proposal, first_design: changed });
  const manual = within(section).getByRole('group', { name: second });
  expect(manual).toHaveTextContent(tls);
  expect(manual).toHaveTextContent(/нет вызова в этом направлении/iu);
  expect(manual).not.toHaveTextContent(' → Без авторизации');
});

it('does not assign one of several parallel contracts to the old call by array position', () => {
  const variant = { ...read, key: 'other', name: 'Проверка часов' };
  const changed = {
    ...review,
    design: { ...review.design, calls: [call, { ...read, name: 'Загрузить' }, variant] },
    connections: [connection, saved, { ...saved, call_key: variant.key, port: 9443 }],
  };
  const section = renderSummary({ ...proposal, first_design: changed });
  const manual = within(section).getByRole('group', { name: second });
  expect(manual).toHaveTextContent(/неоднозначно/iu);
  expect(manual).not.toHaveTextContent('9443');
});

it('distinguishes an unchanged manual connection from overwritten settings after acceptance', () => {
  const section = renderSummary({
    ...proposal,
    status: 'accepted',
    actions: [],
    accepted_version: 8,
    accepted_digest: fixtureHash('accepted'),
    first_design: { ...review, connections: [connection, { ...saved, security: tls }] },
  });
  expect(section).toHaveTextContent(/редакц.*№7.*№8/iu);
  expect(section).not.toHaveTextContent('Принятие заменит');
  const manual = within(section).getByRole('group', { name: second });
  expect(manual).toHaveTextContent('Правили вручную');
  expect(manual).toHaveTextContent(tls + ' без изменений');
});
it('does not infer manual authorship from the text or a broken record', () => {
  const section = renderSummary({
    ...proposal,
    diff: [
      { ...edited, before: '{' },
      { ...edited, before: null, after: edited.before },
    ],
  });
  expect(section).not.toHaveTextContent('Правили вручную');
  expect(section).toHaveTextContent(tls);
});

it('shows when a manually edited call loses a setting and explains how to keep it', () => {
  const section = renderSummary({
    ...proposal,
    first_design: { ...review, connections: [connection, { ...saved, security: null }] },
  });
  expect(within(section).getByRole('group', { name: second })).toHaveTextContent(
    tls + ' → не указано',
  );
  expect(section).toHaveTextContent(/отклоните вариант|повторите правку/iu);
});

it('leaves an incomplete historical transport unlabelled instead of inferring settings', () => {
  const section = renderSummary({
    ...proposal,
    requirement: {
      ...requirement,
      previous: {
        ...previous,
        links: [priorLink, { ...editedLink, transport: null, contract: [endpoint, '443', tls] }],
      },
    },
  });
  const manual = within(section).getByRole('group', { name: second });
  expect(manual).toHaveTextContent(/без названий/iu);
  expect(manual).toHaveTextContent(tls);
  expect(manual).not.toHaveTextContent(/Протокол|Метод|Порт 443 без изменений/u);
});

const renamed = {
  ...review,
  design: {
    ...review.design,
    participants: review.design.participants.map((p) =>
      p.key === 'display' ? { ...p, name: 'Экран' } : p,
    ),
    calls: [
      { ...call, name: 'Вызов расписания экраном' },
      { ...read, name: 'Вызов расписания сервисом' },
    ],
  },
};
it('shows a new direction next to a removed one with the same receiver and exact method without equating them', () => {
  const section = renderSummary({ ...proposal, first_design: renamed });
  const old = within(section).getByRole('group', { name: first });
  const added = within(section).getByRole('group', { name: 'Экран → Сервис расписания' });
  expect(old).toHaveTextContent(/Было.*Порт 443/u);
  expect(added).toHaveTextContent(/Предлагается.*Порт 8443/u);
  expect(added).not.toHaveTextContent(/Правили вручную/u);
  expect(section).toHaveTextContent('Другое имя участника. Сверьте направление.');
  expect(section).not.toHaveTextContent('Порт 443 → 8443');
  expect(within(section).getByRole('group', { name: second })).toHaveTextContent(tls);
  expect(
    screen.queryByText(/Связи пока видны только|Это первая архитектура/u),
  ).not.toBeInTheDocument();
  expect(screen.queryByText(/Затронуто представлений/u)).not.toBeInTheDocument();
});
it('lists the new connection without inferring a rename from the endpoint path alone', () => {
  const section = renderSummary({
    ...proposal,
    first_design: {
      ...renamed,
      connections: [{ ...connection, endpoint: 'POST /halls/17/hours' }, saved],
    },
  });
  expect(
    within(section).getByRole('group', { name: 'Экран → Сервис расписания' }),
  ).toHaveTextContent('Порт 8443');
  expect(section).not.toHaveTextContent(/Другое имя участника/u);
});
it('keeps all new directions separate when the same receiver and method have several possible callers', () => {
  const changed = {
    ...renamed,
    connections: [connection, saved, { ...connection, call_key: 'extra', port: 9443 }],
    design: {
      ...renamed.design,
      calls: [...renamed.design.calls, { ...call, key: 'extra', caller: 'catalog' }],
    },
  };
  const section = renderSummary({ ...proposal, first_design: changed });
  expect(section).not.toHaveTextContent(/Другое имя участника/u);
  expect(section).toHaveTextContent(/неоднозначно/iu);
  expect(
    within(section).getByRole('group', { name: 'Экран → Сервис расписания' }),
  ).toHaveTextContent('Порт 8443');
  expect(
    within(section).getByRole('group', { name: 'Каталог музея → Сервис расписания' }),
  ).toHaveTextContent('Порт 9443');
});

function openComparison(p: ProposalView) {
  render(
    <MemoryRouter>
      <QueryClientProvider client={new QueryClient()}>
        <FirstComposition proposal={p} review={review} editing={false} edit={() => undefined} />
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

it('displays the saved and proposed graphs together, including the two independent ports', async () => {
  const system = {
    kind: 'system',
    name: catalog,
    purpose: 'Внешняя система',
    source: null,
    target: null,
    contract: [],
    data: [],
  };
  openComparison({
    ...proposal,
    requirement: {
      ...requirement,
      previous: {
        ...previous,
        objects: [system, { ...system, name: 'Расписание музея' }],
      },
    },
  });
  const before = screen.getByRole('img', { name: 'Схема вызовов · редакция №7' });
  expect(within(before).getAllByText(catalog)).toHaveLength(1);
  const next = screen.getByRole('img', { name: 'Предварительная схема вызовов' });
  expect(before).toHaveTextContent(
    /Экран посетителя.*HTTPS\/443.*Сервис расписания.*HTTPS\/443.*Каталог музея/u,
  );
  expect(next).toHaveTextContent(
    /Экран посетителя.*HTTPS\/8443.*Сервис расписания.*HTTPS\/443.*Каталог музея/u,
  );
  const expand = screen.getByRole('button', { name: 'Развернуть схему' });
  await userEvent.click(expand);
  expect(within(screen.getByRole('dialog')).getAllByRole('img')).toHaveLength(2);
  await userEvent.click(screen.getByRole('button', { name: 'Закрыть схему' }));
  expect(screen.getByRole('button', { name: 'Развернуть схему' })).toHaveFocus();
});

it('keeps the exact old graph after acceptance and labels the result as a saved revision', () => {
  openComparison({
    ...proposal,
    status: 'accepted',
    actions: [],
    accepted_version: 8,
    accepted_digest: fixtureHash('accepted'),
  });
  expect(screen.getByRole('img', { name: 'Схема вызовов · редакция №7' })).not.toHaveTextContent(
    '8443',
  );
  expect(screen.getByRole('img', { name: 'Схема вызовов · редакция №8' })).toHaveTextContent(
    '8443',
  );
  const comparison = screen.getByRole('region', { name: 'Сравнение вариантов архитектуры' });
  expect(comparison).toHaveTextContent('Стало');
  expect(comparison).not.toHaveTextContent('Предлагается');
  expect(screen.queryByText('Схемы до принятия')).not.toBeInTheDocument();
});
