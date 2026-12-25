import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { expect, it } from 'vitest';
import {
  proposalFixture,
  proposalProgressFixture,
} from '../../../../shared/api/resources/proposal-test-fixtures';
import { fixtureId } from '../../../../shared/api/resources/test-network-fixtures';
import { ProposalCard } from '../proposal-card';
import { setupProposalTests, show } from './proposal-test-fixtures';

const server = setupProposalTests();

it('shows the frozen source, alternative, complete before/after and only server-permitted actions', async () => {
  show(<ProposalCard taskId="task" messageId={proposalFixture.proposal_id} />);
  expect(await screen.findByRole('heading', { name: proposalFixture.request_text })).toBeVisible();
  expect(screen.getByText(proposalFixture.request_text, { selector: 'p' })).not.toBeVisible();
  await userEvent.click(screen.getByText('Запрос архитектора'));
  expect(screen.getByText(proposalFixture.request_text, { selector: 'p' })).toBeVisible();
  expect(screen.getByText(proposalFixture.alternative!)).not.toBeVisible();
  await userEvent.click(screen.getByText('Аргументы и альтернатива'));
  expect(screen.getByText(proposalFixture.alternative!)).toBeVisible();
  expect(screen.getByRole('link', { name: 'BRD § 2' })).toHaveAttribute(
    'href',
    `/api/tasks/task/architecture-draft/revisions/7/sources/${fixtureId('source')}/parsed`,
  );
  await userEvent.click(screen.getByText('Изменения модели (2)'));
  const changed = screen.getByRole('region', { name: 'Вид / nodes' });
  expect(within(changed).getByText('Сервис запросов', { exact: true })).toBeVisible();
  expect(within(changed).getByText('Сервис запросов Загрузчик')).toBeVisible();
  expect(screen.getByText('Проверены каталог и обязательное правило ARCH-02.')).toBeVisible();
  expect(screen.getByRole('button', { name: 'Отклонить' })).toBeEnabled();
  expect(screen.getByRole('button', { name: 'Исправить' })).toBeEnabled();
  expect(screen.queryByRole('button', { name: /Принять/ })).not.toBeInTheDocument();
  await userEvent.click(screen.getByText('Технические сведения предложения'));
  expect(screen.getByText(`Digest базы: ${proposalFixture.base_digest}`)).toBeVisible();
});

it('uses the request subject as the title and preserves the complete schedule in the original request', async () => {
  const request = 'Назначить исполнителя R-02: справочник загружается в 06:00 и готов до 06:15.';
  server.use(
    http.get('/api/tasks/:task/proposals/:proposal', () =>
      HttpResponse.json({ ...proposalFixture, request_text: request }),
    ),
  );
  show(<ProposalCard taskId="task" messageId={proposalFixture.proposal_id} />);
  expect(await screen.findByRole('heading', { name: 'Назначить исполнителя R-02' })).toBeVisible();
  expect(screen.getByText(request, { selector: 'p' })).not.toBeVisible();
  await userEvent.click(screen.getByText('Запрос архитектора'));
  expect(screen.getByText(request, { selector: 'p' })).toBeVisible();
});

it('preserves a literal requirement row inside rationale code', async () => {
  const row = '| R-02 | Загрузка в 06:00; завершение до 06:15. |';
  const code = `\`\`\`text\n${row}\n\`\`\``;
  server.use(
    http.get('/api/tasks/:task/proposals/:proposal', () =>
      HttpResponse.json({
        ...proposalFixture,
        requirement: { ...proposalFixture.requirement, code: 'R-02', text: row },
        rationale: `Проверьте исходный пример:\n${code}`,
      }),
    ),
  );
  show(<ProposalCard taskId="task" messageId={proposalFixture.proposal_id} />);
  expect(
    await screen.findByText(code, { exact: true, collapseWhitespace: false, trim: false }),
  ).toBeVisible();
});

it('polls progress while running and rereads protected details when the attempt finishes', async () => {
  let progressReads = 0;
  let reviewReads = 0;
  server.use(
    http.get('/api/tasks/:task/proposals/:proposal/status', () => {
      progressReads++;
      return HttpResponse.json(
        proposalProgressFixture(progressReads < 3 ? 'running' : 'needs_input'),
      );
    }),
    http.get('/api/tasks/:task/proposals/:proposal', () => {
      reviewReads++;
      return HttpResponse.json(
        progressReads < 3
          ? {
              ...proposalFixture,
              status: 'running',
              rationale: null,
              alternative: null,
              diff: [],
              actions: ['cancel'],
            }
          : {
              ...proposalFixture,
              status: 'needs_input',
              question: 'Кто владеет загрузчиком?',
              diff: [],
              actions: ['revise'],
            },
      );
    }),
  );
  show(<ProposalCard taskId="task" messageId={proposalFixture.proposal_id} />);
  expect(await screen.findByText('ИИ готовит предложение…')).toBeVisible();
  expect(screen.getByText(/Результат появится здесь автоматически/)).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Обновить предложение' })).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Отменить предложение' })).toBeEnabled();
  expect(await screen.findByText('Кто владеет загрузчиком?', {}, { timeout: 4000 })).toBeVisible();
  expect(progressReads).toBe(3);
  expect(reviewReads).toBe(2);
  expect(screen.queryByText('Изменения модели (0)')).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: /Принять/ })).not.toBeInTheDocument();
});

it('associates each claim with its exact rule or related requirement evidence and frozen source', async () => {
  server.use(
    http.get('/api/tasks/:task/proposals/:proposal', () =>
      HttpResponse.json({
        ...proposalFixture,
        evidence: [
          {
            claim: 'Загрузка отделена от обслуживания запросов.',
            ref: 'RULE1',
            analysis_ref: null,
            kind: 'rule',
            entity_id: fixtureId('rule'),
            revision: 2,
            quote: 'Обязанности загрузки и обслуживания запросов должны быть разделены.',
            sources: [
              {
                id: fixtureId('rules-source'),
                quote: 'ARCH-02: отделить загрузку от запросов.',
                locator: 'Каталог и правила § ARCH-02',
                view_url: null,
              },
            ],
          },
          {
            claim: 'Минутная цель не действует при восстановлении.',
            ref: 'REQ2',
            analysis_ref: null,
            kind: 'requirement',
            entity_id: fixtureId('exception'),
            revision: 5,
            quote: 'Во время восстановления допустима задержка до часа.',
            sources: [
              {
                id: fixtureId('exception-source'),
                quote: 'R-06: исключение при восстановлении.',
                locator: 'BRD § R-06',
                view_url: null,
              },
            ],
          },
        ],
        coverage: [
          'Каталог текущей модели рассмотрен целиком.',
          'Внешние системы не входят в рассмотрение.',
        ],
        model_profile:
          '{"model":"local-design","structured_mode":"native_json_schema","output_limit":2048}',
      }),
    ),
  );
  show(<ProposalCard taskId="task" messageId={proposalFixture.proposal_id} />);
  const evidence = await screen.findByRole('region', { name: 'Основания утверждений' });
  await userEvent.click(within(evidence).getByText('Основания утверждений (2)'));
  const rule = within(evidence).getByRole('region', {
    name: 'Загрузка отделена от обслуживания запросов.',
  });
  expect(
    within(rule).getByText('Обязанности загрузки и обслуживания запросов должны быть разделены.'),
  ).toBeVisible();
  expect(within(rule).getByText('Правило · редакция №2')).toBeVisible();
  await userEvent.click(within(rule).getByText('Предметная ссылка'));
  expect(within(rule).getByText('Ссылка в контексте: RULE1')).toBeVisible();
  expect(
    within(rule).getByRole('link', { name: 'Открыть цитату · Каталог и правила § ARCH-02' }),
  ).toHaveAttribute(
    'href',
    `/api/tasks/task/architecture-draft/revisions/7/sources/${fixtureId('rules-source')}/parsed`,
  );
  expect(within(rule).queryByText('R-06: исключение при восстановлении.')).not.toBeInTheDocument();
  const related = within(evidence).getByRole('region', {
    name: 'Минутная цель не действует при восстановлении.',
  });
  expect(within(related).getByText('R-06: исключение при восстановлении.')).toBeVisible();
  expect(
    within(related).getByRole('link', { name: 'Открыть цитату · BRD § R-06' }),
  ).toHaveAttribute(
    'href',
    `/api/tasks/task/architecture-draft/revisions/7/sources/${fixtureId('exception-source')}/parsed`,
  );
  await userEvent.click(screen.getByText('Область рассмотрения'));
  expect(screen.getByText('Каталог текущей модели рассмотрен целиком.')).toBeVisible();
  expect(screen.getByText('Внешние системы не входят в рассмотрение.')).toBeVisible();
  await userEvent.click(screen.getByText('Технические сведения предложения'));
  expect(screen.getByText(/"model":"local-design"/)).toBeVisible();
});
