import { expect, it } from 'vitest';
import { remarkCitationLabels } from './citation-labels';

it('renders only display references, keeping code and existing link targets intact', () => {
  const body = { type: 'text', value: 'Согласно [r0], см. [f2].' };
  const code = { type: 'inlineCode', value: '[r0]' };
  const link = {
    type: 'link',
    url: '/documents?fragment=test',
    children: [{ type: 'text', value: 'f2' }],
  };
  const tree = { type: 'root', children: [body, code, link] };
  remarkCitationLabels()(tree);
  expect(body).toEqual({ type: 'text', value: 'Согласно связанному требованию, см. источник.' });
  expect(code.value).toBe('[r0]');
  expect(link).toEqual({
    type: 'link',
    url: '/documents?fragment=test',
    children: [{ type: 'text', value: 'источник' }],
  });
});
