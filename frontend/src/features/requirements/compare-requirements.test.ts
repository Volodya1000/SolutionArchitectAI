import { describe, it, expect } from 'vitest';
import { compareRequirements } from './compare-requirements';
import type { Requirement } from '../../shared/api/resources/extractions';

function item(text: string, file = 'a', id = crypto.randomUUID()): Requirement {
  return {
    id,
    original_text: text,
    normalized_text: text,
    category: 'functional',
    status: 'needs_review',
    sources: [
      {
        file_id: file,
        version_id: crypto.randomUUID(),
        fragment_id: 'p',
        quote: text,
        sha256: null,
        status: 'verified',
        reason: null,
        locator: null,
      },
    ],
  };
}

describe('сопоставление разных извлечений', () => {
  it('находит изменения по документу и коду, несмотря на порядок, разные версии и новые ID', () => {
    const before = item('R-01. Экран → Сервис, порт 443.');
    const after = item('R-01. Экран → Сервис, порт 8443.');
    const same = item('R-02. Без повторов.');
    const copy = item(same.original_text);
    const added = item('R-03. Открывать повторно.');
    expect(compareRequirements([before, same], [copy, added, after])).toEqual([
      { before, after, code: 'R-01', state: 'changed' },
      { before: same, after: copy, code: 'R-02', state: 'same' },
      { after: added, code: 'R-03', state: 'onlyAfter' },
    ]);
  });
  it('не совмещает одноимённые пункты разных документов', () => {
    const first = item('R-01. Порт 443.');
    const other = item('R-01. Порт 8443.', 'b');
    expect(compareRequirements([first], [other])).toEqual([
      { before: first, code: 'R-01', state: 'onlyBefore' },
      { after: other, code: 'R-01', state: 'onlyAfter' },
    ]);
  });
  it('показывает все повторы, записи без кода и без проверенного источника раздельно', () => {
    const first = item('R-01. Экран.');
    const second = item('R-01. Название.');
    const third = item('R-01. Полное название.');
    const fourth = item('Без номера.');
    const fifth = { ...item('R-05. Подмена.'), sources: [] };
    expect(compareRequirements([first, second, fourth], [third, fifth])).toEqual([
      { before: first, code: 'R-01', state: 'ambiguous' },
      { before: second, code: 'R-01', state: 'ambiguous' },
      { before: fourth, code: 'Кандидат №3', state: 'ambiguous' },
      { after: third, code: 'R-01', state: 'ambiguous' },
      { after: fifth, code: 'Кандидат №2', state: 'ambiguous' },
    ]);
  });
});
