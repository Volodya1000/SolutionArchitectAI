import { useState, type FormEvent } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus, Server, Trash2 } from 'lucide-react';
import type { z } from 'zod';
import { InputValidationError } from '../../shared/api/errors/validation';
import { ApiError } from '../../shared/api/errors/api-error';
import { zProviderCatalog } from '../../shared/api/generated/zod.gen';
import { request } from '../../shared/api/transport/client';
import { Button } from '../../shared/ui/button';

const endpoint = '/model/providers';
const cacheKey = ['provider-catalog'];
type Catalog = z.infer<typeof zProviderCatalog>;
type Item = Catalog['providers'][number];
type Action = { type: 'activate'; item: Item | null } | { type: 'remove'; item: Item };

function loadProviders() {
  return request(endpoint, zProviderCatalog);
}

function providerError(error: unknown) {
  if (error instanceof InputValidationError)
    return 'Проверьте базовый HTTPS-адрес без параметров, идентификатор модели и ключ без пробелов.';
  if (error instanceof ApiError) {
    if (error.code === 'provider_duplicate') return 'Название уже занято. Выберите другое.';
    if (error.code === 'provider_limit')
      return 'Достигнут лимит в 32 профиля. Удалите ненужный профиль.';
    if (error.code === 'provider_busy')
      return 'Идёт другая операция. Дождитесь её завершения и повторите.';

    if (error.status === 409) return 'Профили изменились. Обновите страницу и проверьте выбор.';
  }
  return 'Не удалось обновить настройки. Перезагрузите страницу и проверьте список.';
}

function ProviderForm({ close, saved }: { close: () => void; saved: (value: Catalog) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    setError('');
    setBusy(true);
    try {
      // Keep credentials out of query mutation history and browser storage.
      const value = await request(endpoint, zProviderCatalog, {
        method: 'POST',
        redirect: 'error',
        body: JSON.stringify(Object.fromEntries(data)),
      });
      form.reset();
      saved(value);
    } catch (cause) {
      setError(providerError(cause));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="provider-form" onSubmit={(e) => void submit(e)} autoComplete="off">
      <div className="provider-fields">
        <label>
          Название
          <input name="name" placeholder="Например, OpenAI" required maxLength={64} />
        </label>
        <label>
          Модель
          <input
            name="model"
            placeholder="Идентификатор из кабинета провайдера"
            required
            maxLength={160}
            spellCheck={false}
          />
        </label>
        <label>
          Базовый URL
          <input
            name="base_url"
            type="url"
            placeholder="https://api.openai.com/v1"
            required
            pattern="https://.+"
            maxLength={512}
            spellCheck={false}
          />
        </label>
        <label>
          API-ключ
          <input
            name="api_key"
            type="password"
            required
            maxLength={4096}
            autoComplete="new-password"
            placeholder="Ключ от выбранного провайдера"
          />
        </label>
      </div>
      <p>
        Укажите HTTPS-адрес API без /chat/completions. Ключ хранится в отдельном томе Docker на этом
        компьютере без шифрования. Он не показывается после сохранения.
      </p>
      <p>Сохранение не меняет активную модель и не отправляет запросы провайдеру.</p>
      {error && <p role="alert">{error}</p>}
      <div className="provider-actions">
        <Button type="submit" disabled={busy}>
          Сохранить провайдера
        </Button>
        <Button type="button" variant="outline" onClick={close} disabled={busy}>
          Отмена
        </Button>
      </div>
    </form>
  );
}

async function waitForProvider(id: string | null) {
  for (let attempt = 0; attempt < 35; attempt++) {
    await new Promise((resolve) => setTimeout(resolve, 800));
    const catalog = await loadProviders().catch(() => null);
    if (catalog && catalog.active_id === id) return catalog;
  }
  throw new Error('provider_reload');
}

function Confirmation({
  action,
  activeId,
  close,
  done,
}: {
  action: Action;
  activeId: string | null;
  close: () => void;
  done: (catalog: Catalog) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const name = action.item?.name ?? 'Исходный профиль сервера';
  async function confirm() {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      if (action.type === 'remove') {
        done(
          await request(endpoint + '/' + action.item.id, zProviderCatalog, { method: 'DELETE' }),
        );
      } else {
        const id = action.item?.id ?? null;
        await request(endpoint + '/activate', zProviderCatalog, {
          method: 'POST',
          body: JSON.stringify({ id, expected_active_id: activeId }),
        });
        done(await waitForProvider(id));
      }
    } catch (cause) {
      setError(providerError(cause));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="provider-confirm">
      <strong>{name}</strong>
      {action.type === 'remove' ? (
        <p>Удалить этот профиль и его ключ с сервера?</p>
      ) : (
        <p>
          Сменить модель для всех задач? Сервер приложения кратко перезапустится. Следующие запросы
          могут передавать сообщения и фрагменты документов{' '}
          {action.item ? 'на ' + action.item.base_url : 'провайдеру из конфигурации сервера'}.
        </p>
      )}
      {error && <p role="alert">{error}</p>}
      <div className="provider-actions">
        <Button type="button" disabled={busy} onClick={() => void confirm()}>
          {busy ? 'Применяем…' : action.type === 'remove' ? 'Удалить профиль' : 'Сменить модель'}
        </Button>
        <Button type="button" variant="outline" disabled={busy} onClick={close}>
          Отмена
        </Button>
      </div>
    </div>
  );
}

export function ProviderSettings() {
  const client = useQueryClient();
  const catalog = useQuery({
    queryKey: cacheKey,
    queryFn: loadProviders,
    retry: false,
    refetchOnWindowFocus: false,
  });
  const [action, setAction] = useState<Action | 'add' | null>(null);
  const [notice, setNotice] = useState('');
  const open = (value: Action | 'add') => {
    setNotice('');
    setAction(value);
  };
  function done(value: Catalog) {
    client.setQueryData(cacheKey, value);
    if (action === 'add') setNotice('Провайдер сохранён. Активная модель осталась прежней.');
    else if (action?.type === 'activate') {
      setNotice('Профиль выбран. Теперь можно проверить подключение.');
      void client.invalidateQueries({ queryKey: ['model-connection'] });
    } else setNotice('Профиль удалён.');
    setAction(null);
  }
  if (catalog.isPending) return null;
  if (!catalog.data)
    return (
      <p>
        Управление провайдерами недоступно. Проверьте подключение к локальному приложению и права на
        запись.
      </p>
    );
  const { active_id: activeId, providers } = catalog.data;
  return (
    <section className="provider-settings" aria-label="Провайдеры">
      <div className="settings-heading">
        <h2>Провайдеры</h2>
        {!action && (
          <Button type="button" onClick={() => open('add')}>
            <Plus size={17} aria-hidden="true" />
            Добавить провайдера
          </Button>
        )}
      </div>
      <p>Поддерживаются провайдеры с OpenAI-совместимым API Chat Completions.</p>
      {notice && <p role="status">{notice}</p>}
      {action === 'add' ? (
        <ProviderForm close={() => setAction(null)} saved={done} />
      ) : action ? (
        <Confirmation
          action={action}
          activeId={activeId}
          close={() => setAction(null)}
          done={done}
        />
      ) : null}
      {[null, ...providers].map((item) => {
        const active = (item?.id ?? null) === activeId;
        const title = item?.name ?? 'Исходный профиль сервера';
        return (
          <div className="provider-row" key={item?.id ?? 'default'}>
            <Server size={19} aria-hidden="true" />
            <div>
              <strong>{title}</strong>
              {item && (
                <p>
                  {item.model} · {item.base_url}
                </p>
              )}
            </div>
            {active ? (
              <span className="settings-state">Используется</span>
            ) : (
              <div className="provider-actions">
                <Button
                  type="button"
                  variant="outline"
                  disabled={!!action}
                  onClick={() => open({ type: 'activate', item })}
                >
                  Использовать
                </Button>
                {item && (
                  <Button
                    type="button"
                    variant="outline"
                    aria-label={'Удалить ' + title}
                    disabled={!!action}
                    onClick={() => open({ type: 'remove', item })}
                  >
                    <Trash2 size={16} />
                  </Button>
                )}
              </div>
            )}
          </div>
        );
      })}
    </section>
  );
}
