import { expect, it } from 'vitest';
import type { DocumentVersion } from '../api/documents';
import type { Requirement, SourceRef } from '../api/extractions';
import { fixtureId } from '../api/test-network-fixtures';
import { documentVersionLabel, requirementLabel } from './resource-labels';

const source: SourceRef = {
  file_id: fixtureId('file'),
  version_id: fixtureId('version'),
  fragment_id: fixtureId('fragment'),
  sha256: null,
  locator: null,
  quote: '',
  reason: null,
  status: 'verified',
};
const requirement: Requirement = {
  id: fixtureId('requirement'),
  category: 'functional',
  status: 'needs_review',
  original_text: 'Загрузить справочник до 06:15.',
  normalized_text: 'Ежедневная загрузка справочника.',
  sources: [],
};

it('uses a verified source table code when the formulation omits it', () => {
  expect(
    requirementLabel(
      {
        ...requirement,
        sources: [{ ...source, quote: '| R-02 | Загрузить справочник до 06:15. |' }],
      },
      4,
    ),
  ).toBe('R-02');
});

it('retains a source code explicitly included in the saved original', () => {
  const original = 'N-01 Ответ не более 5 секунд.';
  expect(
    requirementLabel(
      { ...requirement, original_text: original, sources: [{ ...source, quote: original }] },
      0,
    ),
  ).toBe('N-01');
});

it('uses a local candidate number for legacy data without a supported code', () => {
  expect(requirementLabel(requirement, 7)).toBe('Кандидат №8');
  expect(
    requirementLabel(
      {
        ...requirement,
        sources: [
          { ...source, status: 'unverified', quote: 'R-02 Загрузить справочник до 06:15.' },
        ],
      },
      7,
    ),
  ).toBe('Кандидат №8');
});

it('does not borrow an ID from a cross-reference or a neighbouring requirement', () => {
  expect(
    requirementLabel(
      {
        ...requirement,
        sources: [{ ...source, quote: 'Согласовать с R-02. Загрузить справочник до 06:15.' }],
      },
      2,
    ),
  ).toBe('Кандидат №3');
  expect(
    requirementLabel(
      {
        ...requirement,
        sources: [
          { ...source, quote: 'R-01 Получить продажи. R-02 Загрузить справочник до 06:15.' },
        ],
      },
      2,
    ),
  ).toBe('Кандидат №3');
});

it('keeps ambiguous source codes as a local candidate', () => {
  expect(
    requirementLabel(
      {
        ...requirement,
        sources: ['R-02', 'R-03'].map((code) => ({
          ...source,
          quote: `${code} Загрузить справочник до 06:15.`,
        })),
      },
      1,
    ),
  ).toBe('Кандидат №2');
});

it('distinguishes revisions with identical filenames and timestamps using the complete server order', () => {
  const first: DocumentVersion = {
    file_id: fixtureId('file'),
    task_id: fixtureId('task'),
    version_id: fixtureId('v1'),
    original_name: 'BRD.md',
    uploaded_at: '2026-11-27T12:00:00Z',
    mime_type: 'text/markdown',
    size: 1,
    sha256: 'source',
    storage_key: 'fixture',
  };
  const second = { ...first, version_id: fixtureId('v2') };
  const history = [second, first];
  expect(documentVersionLabel(first, history)).toBe('BRD.md · v1');
  expect(documentVersionLabel(second, history)).toBe('BRD.md · v2');
  expect(documentVersionLabel(first)).toBe('BRD.md · версия от 27.11.2026, 12:00:00');
});
