import { expect, it } from 'vitest';
import { resultLocation } from './result-location';

it.each([
  ['tab=requirements&question=q', '#requirement-r', 'requirements', 'requirement-r'],
  ['tab=risks&question=q', '#risk-r', 'risks', 'risk-r'],
  ['tab=unknown', '#decision-d', 'clarifications', 'decision-d'],
  ['questions=blocking', '#risk-r', 'clarifications', null],
] as const)('resolves the selected tab and focus for ?%s%s', (query, hash, tab, targetId) => {
  expect(resultLocation(new URLSearchParams(query), hash)).toEqual({
    tab,
    questionId: null,
    targetId,
  });
});
