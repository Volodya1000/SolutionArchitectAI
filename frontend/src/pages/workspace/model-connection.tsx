import { useLayoutEffect, useRef } from 'react';
import { useLocation, useNavigate } from 'react-router';
import {
  ArrowLeft,
  Boxes,
  RefreshCw,
  SlidersHorizontal,
  MessagesSquare,
  Braces,
} from 'lucide-react';
import { TaskLink } from '../../shared/ui/navigation/task-link';
import { ApiError } from '../../shared/api/errors/api-error';
import type { z } from 'zod';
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
  unavailable: 'Провайдер недоступен. Повторите проверку позднее.',
};

type Profile = z.infer<typeof zModelConnection>;

function useProfile() {
  return useQuery({
    queryKey: ['model-connection'],
    queryFn: () => request('/model/connection', zModelConnection),
    retry: false,
    staleTime: Infinity,
  });
}

export function ModelConnectionIndicator({ active }: { active: boolean }) {
  const location = useLocation();
  const status = useProfile();
  const connection = status.isError ? undefined : status.data;
  const label = connection
    ? connection.model + ' ' + modes[connection.mode]
    : status.isPending
      ? 'Загружаем профиль…'
      : 'Профиль недоступен';
  return (
    <TaskLink
      className="model-indicator"
      to="/model-settings"
      state={location.key}
      onClick={(event) => {
        if (active) event.preventDefault();
      }}
      title={label}
    >
      <SlidersHorizontal size={15} aria-hidden="true" />
      <span className="sr-only">Подключение модели: </span>
      <span>{connection?.model ?? label}</span>{' '}
      {connection && <small>{modes[connection.mode]}</small>}
    </TaskLink>
  );
}

export function ModelSettings({ canReturn }: { canReturn: boolean }) {
  const profile = useProfile();
  const navigate = useNavigate();
  const title = useRef<HTMLHeadingElement>(null);
  useLayoutEffect(() => {
    const trigger = document.activeElement;
    title.current?.focus({ preventScroll: true });
    return () => {
      if (trigger instanceof HTMLElement && trigger.isConnected)
        trigger.focus({ preventScroll: true });
    };
  }, []);
  return (
    <div className="workspace-content model-settings">
      <div className="settings-heading">
        <h1 ref={title} tabIndex={-1}>
          Настройки моделей
        </h1>
        {canReturn ? (
          <Button variant="outline" onClick={() => void navigate(-1)}>
            <ArrowLeft size={16} aria-hidden="true" />
            Назад
          </Button>
        ) : (
          <Button asChild variant="outline">
            <TaskLink to="/">В рабочую область</TaskLink>
          </Button>
        )}
      </div>
      <p>Подключение к модели для всех задач этого рабочего пространства.</p>
      <div className="settings-columns">
        <section aria-label="Текущий профиль">
          <h2>Текущий профиль</h2>
          {profile.isFetching && <p role="status">Загружаем профиль…</p>}
          {profile.isError && (
            <p role="alert">
              Профиль недоступен. Проверьте доступ к серверу приложения и обновите профиль.
            </p>
          )}
          {profile.isSuccess && (
            <div className="settings-model">
              <Boxes size={20} aria-hidden="true" />
              <div>
                <strong>{profile.data.model}</strong>
                <p>{modes[profile.data.mode]}</p>
              </div>
            </div>
          )}
          <Button
            variant="outline"
            disabled={profile.isFetching}
            onClick={() => void profile.refetch()}
          >
            <RefreshCw size={15} aria-hidden="true" />
            Обновить профиль
          </Button>
          <h3>Как изменить подключение</h3>
          <p>
            В папке приложения выполните <code>bash start.sh configure</code>, затем{' '}
            <code>bash start.sh</code>. Вводите ключ только в терминале при скрытом вводе. После
            запуска обновите профиль.
          </p>
        </section>
        {profile.isSuccess && (
          <ConnectionDetails
            key={JSON.stringify(profile.data)}
            connection={profile.data}
            refreshing={profile.isFetching}
          />
        )}
      </div>
    </div>
  );
}

function ConnectionDetails({
  connection,
  refreshing,
}: {
  connection: Profile;
  refreshing: boolean;
}) {
  const check = useMutation({
    mutationFn: () =>
      request('/model/check', zModelCheckResult, {
        method: 'POST',
        body: JSON.stringify({
          config_digest: connection.config_digest,
          model: connection.model,
          endpoint: connection.endpoint,
        }),
      }),
    retry: false,
  });
  return (
    <section aria-label="Подключение модели">
      <div className="settings-heading">
        <h2>Подключение модели</h2>
        <span className="settings-state">
          {checkState(check.status, check.data?.structured_ok)}
        </span>
      </div>
      <dl>
        <div>
          <dt>Адрес сервера</dt>
          <dd>{connection.endpoint}</dd>
        </div>
        <div>
          <dt>Структурированный ответ</dt>
          <dd>{connection.structured_mode}</dd>
        </div>
      </dl>
      <h3>Проверка подключения</h3>
      <p>
        На указанный сервер уйдут короткие запросы для чата и структурированного ответа. Документы и
        история переписки не передаются.
      </p>
      {connection.mode === 'fake' && <p>Тестовая модель не проверяет качество анализа BRD.</p>}
      <Button disabled={refreshing || check.isPending} onClick={() => check.mutate()}>
        {check.isPending ? 'Проверяем…' : 'Проверить подключение'}
      </Button>
      {check.isError && (
        <p role="alert">
          {check.error instanceof ApiError && check.error.status === 409
            ? 'Конфигурация изменилась. Обновите профиль перед проверкой.'
            : 'Проверка не завершена. Проверьте доступность приложения и повторите попытку.'}
        </p>
      )}
      {check.data && <CheckResult result={check.data} />}
    </section>
  );
}

function structuredResult(result: z.infer<typeof zModelCheckResult>) {
  if (!result.chat_ok) return 'не проверялся из-за ошибки чата';
  return result.structured_ok ? 'успешно' : 'ошибка';
}

function checkState(status: string, passed: boolean | undefined) {
  if (status === 'idle') return 'Не проверено';
  if (status === 'pending') return 'Идёт проверка';
  return passed ? 'Проверено' : 'Ошибка проверки';
}

function CheckResult({ result }: { result: z.infer<typeof zModelCheckResult> }) {
  return (
    <div role="status" className="settings-results">
      <p>
        <MessagesSquare size={16} aria-hidden="true" />
        Чат: {result.chat_ok ? 'успешно' : 'ошибка'}
      </p>
      <p>
        <Braces size={16} aria-hidden="true" />
        Структурированный ответ: {structuredResult(result)}
      </p>
      {result.error && (
        <p>
          {errors[result.error] ??
            'Получен несовместимый ответ. Проверьте модель и структурированный режим.'}
        </p>
      )}
    </div>
  );
}
