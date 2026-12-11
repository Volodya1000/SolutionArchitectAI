import { Button } from '../../shared/ui/button';
import { formalCheckError } from '../../shared/api/resources/formal-checks';

export function CheckCommandStatus({
  error,
  pending,
  running,
  replay,
}: {
  error: Error | null;
  pending: boolean;
  running: boolean;
  replay: () => void;
}) {
  return (
    <>
      {error && (
        <p role="alert" className="error-text">
          {formalCheckError(error)}
        </p>
      )}
      {pending && !running && (
        <div className="notice">
          <p>Результат не подтверждён. Сохранена исходная команда и выбранная редакция.</p>
          <Button variant="outline" onClick={replay}>
            Проверить / повторить команду
          </Button>
        </div>
      )}
    </>
  );
}
