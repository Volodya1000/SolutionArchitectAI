import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it } from 'vitest';
import { proposalFixture } from '../../../shared/api/resources/proposal-test-fixtures';
import type { ProposalView } from '../../../shared/api/resources/proposals';
import { fixtureId } from '../../../shared/api/resources/test-network-fixtures';
import { ProposalClaims, ProposalEvidence } from '../evidence/proposal-evidence';
import { ProposalDiagnostics } from './proposal-diagnostics';
import { ProposalTechnical } from './proposal-decision-details';

const wording = 'Получать справочник ежедневно в 06:00; завершать до 06:15.';
const row = `| R-02 | ${wording} |`;

it('shows a coded requirement once and keeps the exact source available', () => {
  render(
    <ProposalEvidence
      requirement={{
        ...proposalFixture.requirement,
        code: 'R-02',
        title: row.slice(0, -2),
        text: row,
        sources: [{ id: fixtureId('source'), quote: row, locator: 'BRD § 2', view_url: null }],
      }}
      taskId={fixtureId('task')}
      version={2}
    />,
  );
  expect(screen.getByRole('heading', { name: 'Требование R-02' })).toBeVisible();
  expect(screen.getAllByText(wording)).toHaveLength(1);
  expect(screen.getByRole('link', { name: 'BRD § 2' })).toBeVisible();
  expect(screen.getByRole('link', { name: 'BRD § 2' })).toHaveAttribute(
    'href',
    `/api/tasks/${fixtureId('task')}/architecture-draft/revisions/2/sources/${fixtureId('source')}/parsed`,
  );
});

it('shares identical typed evidence across claims while keeping a different quote separate', async () => {
  const evidence: ProposalView['evidence'][number] = {
    claim: 'Расписание подтверждено.',
    ref: 'R3',
    kind: 'requirement',
    entity_id: fixtureId('requirement'),
    revision: 2,
    quote: row,
    context_text: row,
    sources: [],
    analysis_ref: null,
  };
  render(
    <ProposalClaims
      taskId={fixtureId('task')}
      proposal={{
        ...proposalFixture,
        evidence: [
          evidence,
          { ...evidence, claim: 'Обслуживание запросов продолжается.', ref: 'R4' },
          {
            ...evidence,
            claim: 'Требуется отдельная проверка.',
            quote: 'Начало загрузки в 06:30.',
            context_text: '',
          },
        ],
      }}
    />,
  );
  await userEvent.click(screen.getByText('Основания утверждений (2)'));
  expect(screen.getAllByText(wording)).toHaveLength(1);
  expect(screen.getByText('Обслуживание запросов продолжается.')).toBeVisible();
  expect(screen.getByText('Начало загрузки в 06:30.')).toBeVisible();
  await userEvent.click(screen.getAllByText('Предметная ссылка')[0]!);
  expect(screen.getByText('Ссылка в контексте: R3, R4')).toBeVisible();
});

it('preserves repeated operations and indentation in an evidence code block', async () => {
  const context = '```python\nif enabled:\n    send()\nsend()\nsend()\n```';
  render(
    <ProposalClaims
      taskId={fixtureId('task')}
      proposal={{
        ...proposalFixture,
        evidence: [
          {
            claim: 'Проверить обработку.',
            ref: 'C1',
            kind: 'object',
            entity_id: fixtureId('loader'),
            revision: 1,
            quote: 'Нужна проверка последовательности.',
            context_text: context,
            sources: [],
            analysis_ref: null,
          },
        ],
      }}
    />,
  );
  await userEvent.click(screen.getByText('Основания утверждений (1)'));
  expect(
    screen.getByText(context, { exact: true, collapseWhitespace: false, trim: false }),
  ).toBeVisible();
});

it('shares an exact fact across subjects without repeating catalog responsibility and preserves both revisions and originals', async () => {
  const context = `name: Загрузчик справочника\nkind: component\nresponsibility: ${row}\nrole: directory_ingestion\nКаталог подтверждён архитектором.`;
  const requirement: ProposalView['evidence'][number] = {
    claim: 'Расписание подтверждено.',
    ref: 'R3',
    kind: 'requirement',
    entity_id: fixtureId('requirement'),
    revision: 2,
    quote: row,
    context_text: row,
    sources: [],
    analysis_ref: null,
  };
  render(
    <ProposalClaims
      taskId={fixtureId('task')}
      proposal={{
        ...proposalFixture,
        evidence: [
          requirement,
          {
            ...requirement,
            claim: 'Назначен исполнитель.',
            ref: 'C2',
            kind: 'object',
            entity_id: fixtureId('loader'),
            revision: 3,
            context_text: context,
          },
        ],
      }}
    />,
  );
  await userEvent.click(screen.getByText('Основания утверждений (2)'));
  expect(screen.getAllByText(wording)).toHaveLength(1);
  expect(screen.getByText('Требование · редакция №2')).toBeVisible();
  expect(screen.getByText('Объект каталога · редакция №3')).toBeVisible();
  expect(screen.getByText('Загрузчик справочника')).toBeVisible();
  expect(screen.getByRole('link', { name: 'R-02' })).toHaveAttribute(
    'href',
    `#proposal-${proposalFixture.proposal_id}-evidence-fact-0`,
  );
  expect(screen.queryByText(context)).not.toBeInTheDocument();
  await userEvent.click(screen.getByText('Исходное основание объекта'));
  expect(screen.getByText(context, { collapseWhitespace: false, trim: false })).toBeVisible();
  const references = screen.getAllByText('Предметная ссылка');
  await userEvent.click(references[0]!);
  await userEvent.click(references[1]!);
  expect(screen.getByText(fixtureId('requirement'))).toBeVisible();
  expect(screen.getByText(fixtureId('loader'))).toBeVisible();
});

it('keeps detailed claims on demand and preserves different evidence and exact references', async () => {
  render(
    <ProposalClaims
      proposal={{
        ...proposalFixture,
        evidence: [
          {
            claim: 'Расписание подтверждено.',
            ref: 'R3',
            kind: 'requirement',
            entity_id: fixtureId('requirement'),
            revision: 2,
            quote: row,
            context_text: `${row}\n${row}`,
            sources: [{ id: fixtureId('source'), quote: row, locator: 'BRD § 2', view_url: null }],
            analysis_ref: null,
          },
          {
            claim: 'Объём требует проверки.',
            ref: 'A2',
            kind: 'answer',
            entity_id: fixtureId('answer'),
            revision: 3,
            quote: 'Ожидается до 50 000 строк.',
            context_text: 'Ожидается до 50 000 строк; оценку ещё не проверяли.',
            sources: [],
            analysis_ref: null,
          },
        ],
      }}
      taskId={fixtureId('task')}
    />,
  );
  expect(screen.getByText('Расписание подтверждено.')).not.toBeVisible();
  await userEvent.click(screen.getByText('Основания утверждений (2)'));
  const claims = screen.getByRole('region', { name: 'Основания утверждений' });
  expect(within(claims).getAllByText(wording)).toHaveLength(1);
  expect(within(claims).getByText('Ожидается до 50 000 строк.')).toBeVisible();
  expect(
    within(claims).getByText('Ожидается до 50 000 строк; оценку ещё не проверяли.'),
  ).toBeVisible();
  await userEvent.click(within(claims).getAllByText('Предметная ссылка')[0]!);
  expect(within(claims).getByText(fixtureId('requirement'))).toBeVisible();
});

it('explains an oversized generation context in Russian and keeps its service code in technical details', async () => {
  const proposal = { ...proposalFixture, diagnostics: ['context_too_large'] };
  render(
    <>
      <ProposalDiagnostics diagnostics={proposal.diagnostics} />
      <ProposalTechnical proposal={proposal} />
    </>,
  );
  expect(
    screen.getByText(
      'Предложение не подготовлено: основание не поместилось в доступное окно модели.',
    ),
  ).toBeVisible();
  expect(screen.getByText('context_too_large', { exact: true })).not.toBeVisible();
  await userEvent.click(screen.getByText('Технические сведения предложения', { exact: true }));
  expect(screen.getByText('context_too_large', { exact: true })).toBeVisible();
});
