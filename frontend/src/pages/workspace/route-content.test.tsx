import { lazy } from 'react';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, Link } from 'react-router';
import { expect, it, vi } from 'vitest';
import { RouteContent } from './route-content';

it('announces loading until a delayed section is ready', async () => {
  let finish!: (value: { default: () => React.ReactNode }) => void;
  const Section = lazy(
    () =>
      new Promise<{ default: () => React.ReactNode }>((resolve) => {
        finish = resolve;
      }),
  );
  render(
    <MemoryRouter>
      <RouteContent>
        <Section />
      </RouteContent>
    </MemoryRouter>,
  );
  expect(screen.getByRole('status')).toHaveTextContent('Загружаем раздел');
  finish({ default: () => <h1>Документы</h1> });
  expect(await screen.findByRole('heading', { name: 'Документы' })).toBeVisible();
  expect(screen.queryByRole('status')).not.toBeInTheDocument();
});

it('shows recovery for a failed chunk and permits navigation to another section', async () => {
  const consoleError = vi.spyOn(console, 'error').mockImplementation(() => undefined);
  const Section = lazy(() => Promise.reject(new Error('Chunk unavailable')));
  try {
    render(
      <MemoryRouter initialEntries={['/documents']}>
        <Link to="/repository">Репозиторий</Link>
        <Routes>
          <Route
            path="/documents"
            element={
              <RouteContent>
                <Section />
              </RouteContent>
            }
          />
          <Route
            path="/repository"
            element={
              <RouteContent>
                <h1>История репозитория</h1>
              </RouteContent>
            }
          />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByRole('alert')).toHaveTextContent('Не удалось открыть раздел');
    expect(screen.getByRole('button', { name: 'Перезагрузить страницу' })).toBeEnabled();
    await userEvent.click(screen.getByRole('link', { name: 'Репозиторий' }));
    expect(await screen.findByRole('heading', { name: 'История репозитория' })).toBeVisible();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  } finally {
    consoleError.mockRestore();
  }
});
