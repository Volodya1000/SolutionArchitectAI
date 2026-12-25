import type { ProposalView } from '../../../shared/api/resources/proposals';

type Review = NonNullable<ProposalView['first_design']>;
type Basis = Extract<ProposalView['requirement'], { digest: string }>;
type Prior = NonNullable<Basis['previous']>;
type Line = { key: string; detail: string };
type Change = { before?: string; after?: string };
type Contract = {
  endpoint?: string | null;
  protocol?: string | null;
  port?: number | null;
  security?: string | null;
  mode?: string | null;
};

export function parameters(contract?: Contract) {
  if (!contract) return [];
  return [
    contract.endpoint,
    contract.protocol,
    contract.port?.toString(),
    contract.security,
    contract.mode,
  ].filter((s): s is string => Boolean(s));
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

function currentLines(review: Review): Line[] {
  const d = review.design;
  const participants = [d.system, ...d.participants, ...d.datasets];
  const names = new Map(participants.map((i) => [i.key, i.name]));
  const name = (key: string) => names.get(key) ?? 'Неизвестный объект';
  return [
    objectLine('system', d.system.name, d.system.purpose),
    ...d.participants.map((p) =>
      objectLine(p.kind === 'external' ? 'system' : p.kind, p.name, p.purpose),
    ),
    ...d.datasets.map((o) => objectLine('data', o.name, o.purpose)),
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
      edgeLine('data_flow', name(f.source), name(f.target), f.name, f.purpose, f.data.map(name)),
    ),
  ];
}

// IDs are allocated per proposal. Equal names and directed endpoints are the
// comparison keys. Match identical records first to preserve parallel calls.
export function compareDesign(prior: Prior, review: Review): Change[] {
  const old = [
    ...prior.objects.map((o) => objectLine(o.kind, o.name, o.purpose)),
    ...prior.links.map((r) =>
      edgeLine(r.kind, r.source ?? '', r.target ?? '', r.name, r.purpose, [
        ...r.data,
        ...r.contract,
      ]),
    ),
  ];
  const available = new Set(currentLines(review));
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
