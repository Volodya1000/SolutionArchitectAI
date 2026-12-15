import { expect, it } from 'vitest';
import { selectedFlowImage } from './selected-flow';
import { dataModelView, firstFlowId, secondFlowId, sourceNode } from './model-data-test-fixtures';

it('highlights only the exact relationship UUID when different flows share endpoints', () => {
  const result = selectedFlowImage(dataModelView, secondFlowId);
  expect(result.highlighted).toBe(true);
  expect(result.focusPoint).toEqual({ x: 250, y: 175 });
  const document = new DOMParser().parseFromString(result.svg, 'image/svg+xml');
  expect(document.querySelectorAll('[data-selected-flow]')).toHaveLength(1);
  expect(document.querySelector('[data-selected-flow]')?.getAttribute('data-selected-flow')).toBe(
    secondFlowId,
  );
  expect(document.querySelector('[data-selected-flow] text')?.textContent).toBe(
    'История изменений',
  );
  expect(document.querySelector('g.link path')?.getAttribute('stroke')).toBe('black');
});

it('reports an unavailable arrow instead of selecting another relationship or a broad SVG group', () => {
  expect(selectedFlowImage(dataModelView, 'missing').highlighted).toBe(false);
  const noLinkGroup = {
    ...dataModelView,
    svg: dataModelView.svg.replaceAll('class="link"', 'class="other"'),
  };
  expect(selectedFlowImage(noLinkGroup, firstFlowId)).toEqual({
    svg: noLinkGroup.svg,
    highlighted: false,
  });
  const wrongEndpoint = {
    ...dataModelView,
    svg: dataModelView.svg.replaceAll(sourceNode.replaceAll('-', ''), 'wrong-source'),
  };
  expect(selectedFlowImage(wrongEndpoint, firstFlowId)).toEqual({
    svg: wrongEndpoint.svg,
    highlighted: false,
  });
});

it('keeps parallel namesakes distinct and preserves selection after renaming', () => {
  for (const name of ['Одинаковая связь', 'E12: API 2 · HTTPS/443']) {
    const view = {
      ...dataModelView,
      svg: dataModelView.svg
        .replace('Получение справочника', name)
        .replace('История изменений', name),
      projection: {
        ...dataModelView.projection,
        edges: dataModelView.projection.edges.map((edge) => ({ ...edge, name, label: name })),
      },
    };
    const result = selectedFlowImage(view, secondFlowId);
    const document = new DOMParser().parseFromString(result.svg, 'image/svg+xml');
    expect(result.highlighted).toBe(true);
    expect(document.querySelectorAll('[data-selected-flow]')).toHaveLength(1);
    expect(document.querySelector('[data-selected-flow]')?.id).toBe(
      `e_${view.projection.edges[1]!.instance_id.replaceAll('-', '')}`,
    );
    expect(document.querySelector('[data-selected-flow] text')?.textContent).toBe(name);
    expect(document.querySelector('g.link path')?.getAttribute('stroke')).toBe('black');
  }
});

it('rejects missing or duplicate UUID metadata even when a visible marker matches', () => {
  const first = dataModelView.projection.edges[0]!.instance_id.replaceAll('-', '');
  const second = dataModelView.projection.edges[1]!.instance_id.replaceAll('-', '');
  for (const svg of [
    dataModelView.svg.replace(`id="e_${second}"`, ''),
    dataModelView.svg.replace(`id="e_${first}"`, `id="e_${second}"`),
    dataModelView.svg.replace(/data-entity-[12]="[^"]*"/g, ''),
  ]) {
    expect(selectedFlowImage({ ...dataModelView, svg }, secondFlowId).highlighted).toBe(false);
  }
});
