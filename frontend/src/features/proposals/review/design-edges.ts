import type { ProposalView } from '../../../shared/api/resources/proposals';
import type { FirstDesignBasis } from '../creation/first-design-command';
import { previousTransport, type Contract } from './semantic-comparison';

type Previous = NonNullable<FirstDesignBasis['previous']>;
type Pair = { previous: Previous; baseVersion: number; acceptedVersion: number | null };
type Design = NonNullable<ProposalView['first_design']>['design'];
export type Preview = Pick<Design, 'calls' | 'flows'> & {
  name: (key: string) => string;
  system?: string;
  comparison?: Pair | null;
  participants?: Design['participants'];
  datasets?: Design['datasets'];
  connections?: NonNullable<ProposalView['first_design']>['connections'];
};
export type Edge = {
  key: string;
  from: string;
  to: string;
  label: string;
  transport?: string | null;
};

function callTransport(settings?: Contract) {
  if (!settings?.port) return null;
  const prefix = settings.protocol ? settings.protocol + '/' : 'Порт ';
  return prefix + String(settings.port);
}

function flowLabel(name: string, data: string[]) {
  const payload = data.join(', ');
  return !payload || name.includes(payload) ? name : name + ' · ' + payload;
}

export function previewEdges(model: Preview, showCalls: boolean): Edge[] {
  if (showCalls)
    return model.calls.map((c) => ({
      key: c.key,
      from: c.caller,
      to: c.target,
      label: c.name,
      transport: callTransport(model.connections?.find((item) => item.call_key === c.key)),
    }));
  return model.flows.map((f) => ({
    key: f.key,
    from: f.source,
    to: f.target,
    label: flowLabel(f.name, f.data.map(model.name)),
  }));
}

export function previousEdges(previous: Previous, calls: boolean): Edge[] {
  const kind = calls ? 'interaction' : 'data_flow';
  return previous.links.flatMap((item, index) => {
    if (item.kind !== kind || !item.source || !item.target) return [];
    const label = calls ? item.name : flowLabel(item.name, item.data);
    const transport = calls ? callTransport(previousTransport(item)) : null;
    return [{ key: String(index), from: item.source, to: item.target, label, transport }];
  });
}

export function previewTitle(model: Preview) {
  return model.comparison?.acceptedVersion ? 'Схемы после принятия' : 'Схемы до принятия';
}
