import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { DiagramSurface } from './diagram-surface';

let resize: (width: number) => void;

function mount() {
  vi.spyOn(window, 'matchMedia').mockReturnValue({ matches: true } as MediaQueryList);
  vi.stubGlobal(
    'ResizeObserver',
    class {
      constructor(callback: ResizeObserverCallback) {
        resize = (width) =>
          callback(
            [{ contentRect: { width } } as ResizeObserverEntry],
            this as unknown as ResizeObserver,
          );
      }
      observe() {}
      disconnect() {}
    },
  );
  render(<DiagramSurface src="/view.svg" title="Потоки" fitWidth />);
  const image = screen.getByRole('img');
  Object.defineProperty(image, 'naturalWidth', { value: 1200 });
  fireEvent.load(image);
  return image;
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it('fits the available content width including widths below the manual minimum', () => {
  const image = mount();
  act(() => resize(960));
  expect(image).toHaveStyle({ width: '960px' });
  expect(screen.getByRole('combobox', { name: 'Масштаб схемы' })).toHaveValue('fit');
  act(() => resize(360));
  expect(image).toHaveStyle({ width: '360px' });
  expect(screen.getByRole('status', { name: 'Текущий масштаб' })).toHaveTextContent('30%');
});

it('keeps a manual scale across resize and can return to automatic fitting', () => {
  const image = mount();
  act(() => resize(960));
  const scale = screen.getByRole('combobox', { name: 'Масштаб схемы' });
  fireEvent.change(scale, { target: { value: '150' } });
  act(() => resize(720));
  expect(image).toHaveStyle({ width: '1800px' });
  expect(scale).toHaveValue('150');
  fireEvent.change(scale, { target: { value: 'fit' } });
  expect(image).toHaveStyle({ width: '720px' });
});

it('explains an image failure while keeping the scale controls available', () => {
  const image = mount();
  fireEvent.error(image);
  expect(screen.getByRole('alert')).toHaveTextContent('Изображение этой редакции недоступно');
  expect(screen.getByRole('combobox', { name: 'Масштаб схемы' })).toBeEnabled();
});
