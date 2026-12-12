import { useMutation, useQuery } from '@tanstack/react-query';
import { request } from '../../shared/api/transport/client';
import { zModelCheckResult, zModelConnection } from '../../shared/api/generated/zod.gen';
import { Button } from '../../shared/ui/button';

const modes = { fake: 'Fake · тестовая', local: 'Локальная', external: 'Внешняя' };
const errors: Record<string, string> = {
  llm_connection: 'Нет соединения. Проверьте адрес модели и доступ из Docker.',
  connection: 'Нет соединения. Проверьте адрес модели и доступ из Docker.',
  llm_rejected: 'Запрос отклонён. Проверьте API-ключ, права и имя модели.',
  rejected: 'Запрос отклонён. Проверьте API-ключ и права доступа.',
  unsupported: 'Модель или адрес несовместимы с выбранным структурированным режимом.',
  timeout: 'Истекло время ожидания. Проверьте адрес и доступность сервера модели.',
  llm_timeout: 'Истекло время ожидания ответа модели.',
  rate_limited: 'Провайдер ограничил число запросов. Проверьте квоту.',
  llm_unavailable: 'Провайдер недоступен или ограничил число запросов.',
};

export function ModelConnectionIndicator() {
  const status = useQuery({
    queryKey: ['model-connection'],
    queryFn: () => request('/model/connection', zModelConnection),
    retry: false,
    staleTime: Infinity,
  });
  const connection = status.data;
  const check = useMutation({
    mutationFn: () =>
      request('/model/check', zModelCheckResult, {
        method: 'POST',
        body: JSON.stringify({
          model: connection?.model,
          endpoint: connection?.endpoint,
          authorized_requests: 2,
        }),
      }),
    retry: false,
  });
  if (!connection)
    return (
      <span role="status">{status.isPending ? 'Загружаем профиль…' : 'Профиль недоступен'}</span>
    );
  return (
    <details className="model-connection">
      <summary className="local-badge">
        {connection.model} · {modes[connection.mode]}
      </summary>
      <section className="model-connection-panel" aria-label="Подключение модели">
        <strong>{connection.model}</strong>
        <p>
          {modes[connection.mode]} · {connection.endpoint}
        </p>
        <p>Структурированный режим: {connection.structured_mode}</p>
        {connection.mode === 'fake' && <p>Тестовая модель. Качество анализа BRD не проверяется.</p>}
        <p>
          Проба чата и JSON без BRD: до 2 запросов, без повторов и запросов метаданных. Лимит ответа
          каждого запроса: {connection.output_limit} токенов. Для внешней модели это расходует ваш
          бюджет.
        </p>
        <p>Настройка: ./start.sh configure, затем ./start.sh. Ключ вводится скрыто.</p>
        <Button disabled={check.isPending} onClick={() => check.mutate()}>
          {check.isPending ? 'Проверяем…' : 'Разрешить до 2 запросов и проверить'}
        </Button>
        {check.data && (
          <p role="status">
            Чат: {check.data.chat_ok ? 'успешно' : 'не пройден'}. JSON:{' '}
            {check.data.structured_ok ? 'успешно' : 'не пройден'}. Запросов: {check.data.requests}.
            {check.data.error &&
              ` ${errors[check.data.error] ?? 'Получен несовместимый ответ. Проверьте модель и структурированный режим.'}`}
          </p>
        )}
        {check.isError && (
          <p role="alert">
            Проверка не завершена. Обновите профиль и проверьте доступность приложения.
            Автоматического повтора нет.
          </p>
        )}
      </section>
    </details>
  );
}
