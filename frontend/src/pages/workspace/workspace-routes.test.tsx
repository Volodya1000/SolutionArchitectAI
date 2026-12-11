import { render, screen } from '@testing-library/react';
import { MemoryRouter, Outlet } from 'react-router';
import { expect, it, vi } from 'vitest';
import { WorkspaceRoutes } from './workspace-routes';

// Keep the real route matching, lazy imports, Suspense and error boundaries.
// Feature behavior and task authorization have their own component suites.
vi.mock('./workspace-route', () => ({ WorkspaceRoute: () => <Outlet /> }));
vi.mock('../../features/repository', () => ({ Repository: () => <h1>Репозиторий</h1> }));
vi.mock('../../features/model', () => ({ ModelWorkspace: () => <h1>Модель и схемы</h1> }));
vi.mock('../../features/proposals', () => ({ Proposals: () => <h1>Предложения</h1> }));
vi.mock('../../features/decision-memory', () => ({ DecisionMemoryPage: () => <h1>Решения</h1> }));

const addresses = (
  [
    ['/repository', 'Репозиторий'],
    ['/model', 'Модель и схемы'],
    ['/proposals', 'Предложения'],
    ['/proposals/saved-proposal', 'Предложения'],
    ['/decisions', 'Решения'],
    ['/decisions/saved-decision', 'Решения'],
  ] as const
).flatMap(([route, heading]): [string, string][] => [
  [route, heading],
  [`/tasks/task-a${route}`, heading],
]);

it.each(addresses)('opens the preserved address %s as %s', async (address, heading) => {
  render(
    <MemoryRouter initialEntries={[address]}>
      <WorkspaceRoutes />
    </MemoryRouter>,
  );
  expect(await screen.findByRole('heading', { name: heading })).toBeVisible();
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
});
