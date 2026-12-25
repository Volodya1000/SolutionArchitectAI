import { expect, it } from 'vitest';
import { accessName, approvalName, attributeName, kindName, qualityName } from './model-format';

it.each(['constructor', 'toString', 'hasOwnProperty'])(
  'keeps the model label %s as text even when it names an inherited property',
  (name) => {
    expect(attributeName(name)).toBe(name);
    expect(kindName(name)).toBe(name);
    expect(qualityName(name)).toBe(name);
    expect(approvalName(name)).toBe(name);
    expect(accessName(name)).toBe(name);
  },
);

it('keeps translated labels and the display fallback for custom attributes', () => {
  expect(kindName('component')).toBe('Компонент');
  expect(qualityName('needs_review')).toBe('Требует проверки');
  expect(approvalName('not_requested')).toBe('Не запрошено');
  expect(accessName('read_write')).toBe('Чтение и запись');
  expect(attributeName('transfer_window')).toBe('Окно передачи');
  expect(attributeName('source_port')).toBe('source port');
});
