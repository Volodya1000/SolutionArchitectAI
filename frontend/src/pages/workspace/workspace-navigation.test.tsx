import { QueryClient, QueryClientProvider, skipToken, useQuery } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Link, MemoryRouter } from 'react-router';
import { expect, it, vi } from 'vitest';
import { fixtureId } from '../../shared/api/resources/test-network-fixtures';
import { overviewKey } from '../../shared/api/resources/overview';
import { WorkspaceNavigation } from './workspace-navigation';
import type { WorkspaceSection } from './workspace-types';
import { useWorkspaceContext } from './workspace-overview-cache';

function showNavigation(path: string, section: WorkspaceSection, client = new QueryClient()) {
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <ConnectedNavigation section={section} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function ConnectedNavigation({ section }: { section: WorkspaceSection }) {
  const context = useWorkspaceContext();
  return (
    <>
      <WorkspaceNavigation section={section} {...context} />
      <Link to="/">Последний анализ</Link>
      <Link to={`/?run=${fixtureId('analysis-b')}`}>Анализ B</Link>
    </>
  );
}

it('opens questions and requirements in the same analysis and updates the current menu item', async () => {
  const run = fixtureId('selected-analysis');
  showNavigation(`/requirements?run=${run}`, 'requirements');
  const requirements = screen.getByRole('link', { name: 'Требования' });
  const questions = screen.getByRole('link', { name: 'Вопросы' });
  expect(requirements).toHaveAttribute('aria-current', 'page');
  expect(questions).not.toHaveAttribute('aria-current');
  expect(questions).toHaveAttribute(
    'href',
    `/questions?run=${run}&tab=clarifications&questions=open`,
  );

  await userEvent.click(questions);

  expect(questions).toHaveAttribute('aria-current', 'page');
  expect(requirements).not.toHaveAttribute('aria-current');
  expect(requirements).toHaveAttribute('href', `/requirements?run=${run}`);

  await userEvent.click(requirements);

  expect(requirements).toHaveAttribute('aria-current', 'page');
  expect(questions).not.toHaveAttribute('aria-current');
});

it.each([
  ['?question=selected', 'Вопросы'],
  ['#question-selected', 'Вопросы'],
  ['#decision-selected', 'Вопросы'],
  ['?questions=open', 'Вопросы'],
  ['?tab=clarifications', 'Вопросы'],
  ['?tab=requirements&question=selected', 'Требования'],
  ['?tab=risks&question=selected', 'Требования'],
])('highlights %s as %s from a direct history URL', (query, selected) => {
  showNavigation(`/requirements${query}`, 'requirements');
  expect(screen.getByRole('link', { name: selected })).toHaveAttribute('aria-current', 'page');
  const other = selected === 'Вопросы' ? 'Требования' : 'Вопросы';
  expect(screen.getByRole('link', { name: other })).not.toHaveAttribute('aria-current');
});

it('marks the artifact location and restores the overview page on return', async () => {
  const run = fixtureId('selected-analysis');
  showNavigation(`/?run=${run}`, 'overview');
  const overview = screen.getByRole('link', { name: 'Обзор проектирования' });
  const architecture = screen.getByRole('link', { name: 'Модель и схемы' });
  const artifacts = screen.getByRole('link', { name: 'Итоговые артефакты' });
  expect(overview).toHaveAttribute('aria-current', 'page');

  expect(architecture).toHaveAttribute('href', `/model?run=${run}`);
  expect(architecture).not.toHaveAttribute('aria-current');

  expect(artifacts).toHaveAttribute('href', `/artifacts?run=${run}`);
  await userEvent.click(artifacts);

  expect(artifacts).toHaveAttribute('aria-current', 'page');
  expect(architecture).not.toHaveAttribute('aria-current');
  expect(overview).not.toHaveAttribute('aria-current');

  await userEvent.click(overview);

  expect(overview).toHaveAttribute('aria-current', 'page');
  expect(artifacts).not.toHaveAttribute('aria-current');
});

it('uses the already loaded analysis for questions when the overview URL has no run', () => {
  const run = fixtureId('latest-analysis');
  const client = new QueryClient();
  client.setQueryData([...overviewKey, null], {
    project: { title: 'Проект отчётности' },
    selected_analysis: { id: run },
  });
  showNavigation('/', 'overview', client);
  expect(screen.getByRole('link', { name: 'Вопросы' })).toHaveAttribute(
    'href',
    `/questions?run=${run}&tab=clarifications&questions=open`,
  );
});

it('uses the exact explicit or default cache regardless of query insertion order', async () => {
  const analysisA = fixtureId('analysis-a');
  const analysisB = fixtureId('analysis-b');
  const analysisC = fixtureId('latest-analysis-c');
  const client = new QueryClient();
  client.setQueryData([...overviewKey, null], {
    project: { title: 'Последний проект' },
    selected_analysis: { id: analysisC },
  });
  client.setQueryData([...overviewKey, analysisA], {
    project: { title: 'Проект A' },
    selected_analysis: { id: analysisA },
  });
  client.setQueryData([...overviewKey, analysisB], {
    project: { title: 'Проект B' },
    selected_analysis: { id: analysisB },
  });
  showNavigation(`/?run=${analysisA}`, 'overview', client);
  const questions = screen.getByRole('link', { name: 'Вопросы' });
  expect(questions).toHaveAttribute(
    'href',
    `/questions?run=${analysisA}&tab=clarifications&questions=open`,
  );
  expect(screen.getByText('Проект A')).toBeVisible();

  await userEvent.click(screen.getByRole('link', { name: 'Анализ B' }));

  expect(questions).toHaveAttribute(
    'href',
    `/questions?run=${analysisB}&tab=clarifications&questions=open`,
  );
  expect(screen.getByText('Проект B')).toBeVisible();

  await userEvent.click(screen.getByRole('link', { name: 'Последний анализ' }));

  expect(questions).toHaveAttribute(
    'href',
    `/questions?run=${analysisC}&tab=clarifications&questions=open`,
  );
  expect(screen.getByText('Последний проект')).toBeVisible();
});

it('updates the menu after the task panel opens without updating it during render', async () => {
  const client = new QueryClient();
  const run = fixtureId('panel-analysis');
  function TaskPanel() {
    useQuery({
      queryKey: [...overviewKey, null],
      initialData: { project: { title: 'Проект панели' }, selected_analysis: { id: run } },
      queryFn: skipToken,
    });
    return null;
  }
  const workspace = (open: boolean) => (
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <ConnectedNavigation section="overview" />
        {open && <TaskPanel />}
      </MemoryRouter>
    </QueryClientProvider>
  );
  const errors = vi.spyOn(console, 'error');
  try {
    const { rerender } = render(workspace(false));
    expect(screen.getByText('Локальный проект')).toBeVisible();
    rerender(workspace(true));
    expect(await screen.findByText('Проект панели')).toBeVisible();
    expect(screen.getByRole('link', { name: 'Вопросы' })).toHaveAttribute(
      'href',
      `/questions?run=${run}&tab=clarifications&questions=open`,
    );
    expect(errors).not.toHaveBeenCalled();
  } finally {
    errors.mockRestore();
  }
});

it('leaves an uncached default analysis to the requirements screen', () => {
  const client = new QueryClient();
  client.setQueryData([...overviewKey, fixtureId('old-analysis')], {
    project: { title: 'Старый проект' },
    selected_analysis: { id: fixtureId('old-analysis') },
  });
  showNavigation('/', 'overview', client);
  expect(screen.getByRole('link', { name: 'Вопросы' })).toHaveAttribute(
    'href',
    '/questions?tab=clarifications&questions=open',
  );
  expect(screen.getByText('Локальный проект')).toBeVisible();
});

it('marks the model workspace as a separate page with the same analysis context', () => {
  const run = fixtureId('model-analysis');
  showNavigation(`/model?run=${run}`, 'model');
  expect(screen.getByRole('link', { name: 'Модель и схемы' })).toHaveAttribute(
    'aria-current',
    'page',
  );
  expect(screen.getByRole('link', { name: 'Модель и схемы' })).toHaveAttribute(
    'href',
    `/model?run=${run}`,
  );
  expect(screen.getByRole('link', { name: 'Обзор проектирования' })).not.toHaveAttribute(
    'aria-current',
  );
});

it('opens model settings from the menu without a selected task', () => {
  showNavigation('/', 'overview');
  expect(screen.getByRole('link', { name: 'Настройки моделей' })).toHaveAttribute(
    'href',
    '/model-settings',
  );
  expect(screen.queryByText('Рабочее место архитектора')).not.toBeInTheDocument();
});
