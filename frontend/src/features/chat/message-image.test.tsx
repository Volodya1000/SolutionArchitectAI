import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { MessageImage } from './message-image';

it('provides an accessible original image link and an error fallback', () => {
  render(<MessageImage src="/portrait.png" alt="Синтетический портрет" />);
  const image = screen.getByRole('img', { name: 'Синтетический портрет' });
  expect(
    screen.getByRole('link', { name: /Открыть изображение: Синтетический портрет/ }),
  ).toHaveAttribute('href', '/portrait.png');
  fireEvent.error(image);
  expect(screen.getByRole('status')).toHaveTextContent(
    'Не удалось загрузить изображение: Синтетический портрет.',
  );
  expect(screen.queryByRole('img')).not.toBeInTheDocument();
  expect(screen.getByRole('link')).toHaveAttribute('target', '_blank');
});

it('explains a missing source without rendering a broken image or empty link', () => {
  render(<MessageImage alt="Пример" />);
  expect(screen.getByText('Изображение недоступно: Пример')).toBeVisible();
  expect(screen.queryByRole('link')).not.toBeInTheDocument();
});
