import type { ModelView } from '../../shared/api/resources/diagrams';

export function selectedFlowImage(
  view: ModelView,
  relationshipId: string | null,
): { svg: string; highlighted: boolean; focusPoint?: { x: number; y: number } | undefined } {
  const edge = view.projection.edges.find((item) => item.entity_id === relationshipId);
  if (!edge) return { svg: view.svg, highlighted: false };
  const document = new DOMParser().parseFromString(view.svg, 'image/svg+xml');
  const groups = [...document.querySelectorAll('g.link')].filter(
    (item) => item.id === `e_${edge.instance_id.replaceAll('-', '')}`,
  );
  const group = groups.length === 1 ? groups[0] : undefined;
  if (!group || !matchingEndpoints(group, edge)) return { svg: view.svg, highlighted: false };
  const label = group.querySelector('text') ?? undefined;
  group.setAttribute('data-selected-flow', edge.entity_id);
  group.querySelectorAll('path, line, polygon').forEach((item) => {
    item.setAttribute('stroke', '#6842c2');
    item.setAttribute('stroke-width', '3');
    item.setAttribute(
      'style',
      `${item.getAttribute('style') ?? ''};stroke:#6842c2;stroke-width:3;${item.tagName.toLowerCase() === 'polygon' ? 'fill:#6842c2;' : ''}`,
    );
    if (item.tagName.toLowerCase() === 'polygon') item.setAttribute('fill', '#6842c2');
  });
  group.querySelectorAll('text').forEach((item) => {
    item.setAttribute('fill', '#5931ad');
    item.setAttribute('font-weight', '700');
  });
  return {
    svg: new XMLSerializer().serializeToString(document.documentElement),
    highlighted: true,
    focusPoint: labelPosition(label),
  };
}

function labelPosition(label: Element | undefined): { x: number; y: number } | undefined {
  const x = label?.getAttribute('x');
  const y = label?.getAttribute('y');
  if (x === null || y === null || x === undefined || y === undefined) return undefined;
  const point = { x: Number(x), y: Number(y) };
  return Number.isFinite(point.x) && Number.isFinite(point.y) ? point : undefined;
}

function matchingEndpoints(
  group: Element,
  edge: ModelView['projection']['edges'][number],
): boolean {
  const source = group.getAttribute('data-entity-1');
  const target = group.getAttribute('data-entity-2');
  return (
    source === `n_${edge.source_node_id.replaceAll('-', '')}` &&
    target === `n_${edge.target_node_id.replaceAll('-', '')}`
  );
}
