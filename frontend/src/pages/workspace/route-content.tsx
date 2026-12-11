import { Component, Suspense, type ReactNode } from 'react';
import { useLocation } from 'react-router';
import { Button } from '../../shared/ui/button';

export function RouteContent({ children }: { children: ReactNode }) {
  const { pathname } = useLocation();
  return (
    <RouteErrorBoundary key={pathname}>
      <Suspense fallback={<p role="status">Загружаем раздел…</p>}>{children}</Suspense>
    </RouteErrorBoundary>
  );
}

class RouteErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  override state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  override render() {
    if (this.state.failed)
      return (
        <section role="alert">
          <h2>Не удалось открыть раздел</h2>
          <p>
            Проверьте подключение и перезагрузите страницу. Сохранённые команды и черновики
            останутся доступны.
          </p>
          <Button variant="outline" onClick={() => window.location.reload()}>
            Перезагрузить страницу
          </Button>
        </section>
      );
    return this.props.children;
  }
}
