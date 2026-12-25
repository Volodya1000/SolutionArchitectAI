import { render, screen, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { proposalChoicesFixture } from '../../../shared/api/resources/proposal-test-fixtures';
import { initialDraft } from './proposal-draft';
import { ProposalChoiceFields } from './proposal-fields';

it.each([
  ['| R-01 | Принимать продажи', 'R-01 · Принимать продажи'],
  ['| R-01 | Принимать продажи |', 'R-01 · Принимать продажи'],
  ['R-01 · Принимать продажи', 'R-01 · Принимать продажи'],
  ['| R-02 | Связанное условие |', 'R-01 · R-02 · Связанное условие'],
  ['R-010 · Другое условие', 'R-01 · R-010 · Другое условие'],
])('показывает код один раз и сохраняет другие ссылки в заголовке «%s»', (title, label) => {
  const requirement = { ...proposalChoicesFixture.requirements[0]!, title };
  render(
    <ProposalChoiceFields
      choices={{ ...proposalChoicesFixture, requirements: [requirement] }}
      draft={initialDraft('proposal-options', undefined, undefined, undefined)}
      taskId="task"
      setDraft={vi.fn()}
    />,
  );
  const options = within(screen.getByRole('combobox', { name: 'Требование' }));
  expect(options.getByRole('option', { name: label })).toHaveValue(requirement.id);
});
