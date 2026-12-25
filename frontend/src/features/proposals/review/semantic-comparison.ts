import type { ProposalView } from '../../../shared/api/resources/proposals';

type Review = NonNullable<ProposalView['first_design']>;
type Basis = Extract<ProposalView['requirement'], { digest: string }>;
type Prior = NonNullable<Basis['previous']>;
type Line = { key: string; detail: string };
type Change = { before?: string; after?: string };
export type Contract = {
  endpoint?: string | null;
  protocol?: string | null;
  port?: number | string | null;
  security?: string | null;
  mode?: string | null;
};

export const connectionFields = [
  ['endpoint', 'Метод'],
  ['protocol', 'Протокол'],
  ['port', 'Порт'],
  ['security', 'Защита и доступ'],
  ['mode', 'Режим вызова'],
] as const;

export function parameters(contract?: Contract) {
  if (!contract) return [];
  return connectionFields.flatMap(([key, label]) => {
    const value = contract[key];
    return value ? [label + ' — ' + String(value)] : [];
  });
}

export function previousTransport(item: Prior['links'][number]) {
  if (item.transport) return item.transport;
  // Older comparisons discarded empty slots, so only complete records are unambiguous.
  if (item.contract.length === connectionFields.length) {
    const [endpoint = null, protocol = null, port = null, security = null, mode = null] =
      item.contract;
    return { endpoint, protocol, port, security, mode };
  }
  return undefined;
}

function previousParameters(item: Prior['links'][number]) {
  const settings = previousTransport(item);
  return settings ? parameters(settings) : item.contract;
}

function objectLine(kind: string, name: string, purpose: string): Line {
  return { key: JSON.stringify([kind, name]), detail: name + ' — ' + purpose };
}
function edgeLine(
  kind: string,
  from: string,
  to: string,
  name: string,
  purpose: string,
  fields: string[],
): Line {
  const type = kind === 'interaction' ? 'Вызов' : 'Поток';
  const pair = from + ' → ' + to;
  return {
    key: JSON.stringify([kind, from, to]),
    detail: [type + ' · ' + pair, name, ...fields, purpose].join(' · '),
  };
}

function ownership(purpose: string, owner?: string | null, storage?: string | null) {
  return [purpose, owner && 'Владелец — ' + owner, storage && 'Хранение — ' + storage]
    .filter(Boolean)
    .join(' · ');
}
function linkage(call?: string | null, access?: string | null) {
  const flags: Record<string, string> = {
    read: 'Чтение',
    write: 'Запись',
    read_write: 'Чтение и запись',
  };
  const mode = access && flags[access];
  return [...(call ? ['Вызов — ' + call] : []), ...(mode ? [mode] : [])];
}

function currentLines(review: Review): Line[] {
  const d = review.design;
  const participants = [d.system, ...d.participants, ...d.datasets];
  const names = new Map(participants.map((i) => [i.key, i.name]));
  const name = (key: string) => names.get(key) ?? 'Неизвестный объект';
  const calls = new Map(d.calls.map((c) => [c.key, c.name]));
  return [
    objectLine('system', d.system.name, d.system.purpose),
    ...d.participants.map((p) =>
      objectLine(p.kind === 'external' ? 'system' : p.kind, p.name, p.purpose),
    ),
    ...d.datasets.map((o) =>
      objectLine(
        'data',
        o.name,
        ownership(o.purpose, name(o.owner), o.storage ? name(o.storage) : undefined),
      ),
    ),
    ...d.calls.map((c) =>
      edgeLine(
        'interaction',
        name(c.caller),
        name(c.target),
        c.name,
        c.purpose,
        parameters(review.connections?.find((item) => item.call_key === c.key)),
      ),
    ),
    ...d.flows.map((f) =>
      edgeLine('data_flow', name(f.source), name(f.target), f.name, f.purpose, [
        ...f.data.map(name),
        ...linkage(f.call ? calls.get(f.call) : undefined, f.access),
      ]),
    ),
  ];
}

// IDs are allocated per proposal. Equal names and directed endpoints are the
// comparison keys. Match identical records first to preserve parallel calls.
export function compareDesign(prior: Prior, review: Review): Change[] {
  const old = [
    ...prior.objects.map((o) =>
      objectLine(o.kind, o.name, ownership(o.purpose, o.owner, o.storage)),
    ),
    ...prior.links.map((r) =>
      edgeLine(r.kind, r.source ?? '', r.target ?? '', r.name, r.purpose, [
        ...r.data,
        ...previousParameters(r),
        ...linkage(r.call, r.access),
      ]),
    ),
  ];
  return compareLines(old, currentLines(review));
}

export function compareDecisions(prior: Prior, review: Review) {
  const current = review.design;
  const before = prior.decisions.map((decision, index) => ({
    key: 'decision',
    detail: [decision, prior.alternatives?.[index]].filter(Boolean).join('\n'),
  }));
  const after = [
    {
      key: 'decision',
      detail: current.rationale + '\n' + current.alternative + ' ' + current.consequences,
    },
    ...current.assumptions.map((a) => ({
      key: 'decision',
      detail:
        'Допущение: ' +
        a.text +
        ' Проверяет ' +
        a.responsible +
        '. ' +
        a.verify +
        ' Риск: ' +
        a.risk +
        '\n' +
        a.mitigation,
    })),
  ];
  return compareLines(before, after);
}

function compareLines(old: Line[], nextLines: Line[]): Change[] {
  const available = new Set(nextLines);
  const changed = old.filter((row) => {
    const same = [...available].find((next) => next.key === row.key && next.detail === row.detail);
    if (!same) return true;
    available.delete(same);
    return false;
  });
  const result: Change[] = changed.map((row) => {
    const matches = [...available].filter((next) => next.key === row.key);
    if (matches.length !== 1 || changed.filter((item) => item.key === row.key).length !== 1)
      return { before: row.detail };
    const next = matches[0]!;
    available.delete(next);
    return { before: row.detail, after: next.detail };
  });
  return [...result, ...[...available].map((next) => ({ after: next.detail }))];
}
