import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { ProposalDiagnostic } from './proposal-diagnostic';

it('distinguishes a local size estimate from a provider limit and keeps the technical detail', () => {
  const diagnostic = 'context_too_large estimated=42543 available=32256';
  const { rerender } = render(<ProposalDiagnostic diagnostic={diagnostic} />);
  expect(screen.getByText(/42543, доступно 32256/)).toBeVisible();
  expect(screen.getByText(diagnostic)).not.toBeVisible();
  rerender(<ProposalDiagnostic diagnostic="rate_limited" />);
  expect(screen.getByText(/частоту запросов/)).toBeVisible();
  rerender(<ProposalDiagnostic diagnostic="evidence_invalid missing_decision A2" />);
  expect(screen.getByText(/принятые решения/)).toBeVisible();
  rerender(<ProposalDiagnostic diagnostic="evidence_invalid missing_explicit_call" />);
  expect(screen.getByText(/пропустил вызов из BRD/)).toBeVisible();
  expect(screen.getByText('evidence_invalid missing_explicit_call')).not.toBeVisible();
});

it('explains a pending architect review without exposing raw identifiers by default', () => {
  const diagnostic = 'support_applicability_unknown: item-id result.rationale.evidence';
  const { rerender } = render(<ProposalDiagnostic diagnostic={diagnostic} />);
  expect(screen.getByText(/Проверить применимость ограничений/)).toBeVisible();
  expect(screen.getByText(diagnostic)).not.toBeVisible();
  rerender(<ProposalDiagnostic diagnostic="evidence_invalid quote_not_in_referenced_fact" />);
  expect(screen.getByText(/дословно/)).toBeVisible();
});

it.each([
  ['rate_limited', /429.*позже/iu],
  ['connection', /соединение с сервисом модели/iu],
  ['unavailable', /сервис модели временно недоступен/iu],
  ['timeout', /время ожидания ответа на один запрос/iu],
  ['deadline_exceeded', /общее время.*очеред/iu],
  ['execution_interrupted', /подготовка предложения прервана/iu],
  ['schema_invalid', /формату предложения/iu],
  ['evidence_invalid paired_call_count', /общий контракт.*два вызова/iu],
  ['evidence_invalid mirrored_read', /возврат данных.*встречн/iu],
  ['evidence_invalid ambiguous_call_contract', /однозначно.*параметры.*вызов/iu],
  ['budget_exhausted timeout', /предел запросов.*время ожидания ответа на один запрос/iu],
  [
    'budget_exhausted evidence_invalid missing_explicit_call',
    /предел запросов.*пропустил вызов из BRD/iu,
  ],
])('explains %s without exposing technical codes by default', (diagnostic, message) => {
  render(<ProposalDiagnostic diagnostic={diagnostic} />);
  expect(screen.getByText(message)).toBeVisible();
  expect(screen.getByText(diagnostic)).not.toBeVisible();
});
