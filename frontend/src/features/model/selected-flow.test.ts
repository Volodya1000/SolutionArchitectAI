import { expect, it } from 'vitest';
import { selectedFlowImage } from './selected-flow';
import { dataModelView, firstFlowId, secondFlowId, sourceNode } from './model-data-test-fixtures';

it('highlights only the exact relationship marker when different flows share endpoints', () => {
  const result = selectedFlowImage(dataModelView, secondFlowId);
  expect(result.highlighted).toBe(true);
  expect(result.focusPoint).toEqual({ x: 250, y: 175 });
  const document = new DOMParser().parseFromString(result.svg, 'image/svg+xml');
  expect(document.querySelectorAll('[data-selected-flow]')).toHaveLength(1);
  expect(document.querySelector('[data-selected-flow]')?.getAttribute('data-selected-flow')).toBe(
    secondFlowId,
  );
  expect(document.querySelector('[data-selected-flow] text')?.textContent).toBe(
    'E2: История изменений',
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
