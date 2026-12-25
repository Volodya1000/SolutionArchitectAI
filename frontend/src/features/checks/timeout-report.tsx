import { useRef, useState } from 'react';
import {
  measurementFile,
  type Measurement,
  type Report,
  type TimeoutPlan,
} from '../../shared/api/resources/checks';
import { Button } from '../../shared/ui/button';
import type { CheckActions } from './check-form';

type Rule = Extract<Report['command']['declaration'], { kind: 'timeout' }>;
type UploadProps = CheckActions & { plan: TimeoutPlan; rule: Rule };

const environments = {
  loopback: 'Учебный запрос к локальному серверу',
  integration: 'Интеграционный стенд',
  production: 'Рабочая среда',
};

function downloadPlan(plan: TimeoutPlan) {
  const blob = new Blob([JSON.stringify(plan, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = 'timeout-plan.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function response(sample: Measurement) {
  const result = sample.result;
  if (result.kind === 'response') return 'HTTP ' + result.status_code;
  return result.kind === 'timeout' ? 'Истёк тайм-аут' : 'Ошибка сети';
}

function Observation({ sample }: { sample: Measurement }) {
  const elapsed = (sample.elapsed_us / 1000).toLocaleString('ru-RU', { maximumFractionDigits: 3 });
  return (
    <div className="check-observation">
      <strong>{environments[sample.environment]}</strong>
      <p>
        {sample.method} · {response(sample)} · {elapsed} мс
      </p>
      <p>{new Date(sample.measured_at).toLocaleString('ru-RU')}</p>
      {sample.environment === 'loopback' && (
        <p>
          Заданная задержка · {sample.simulated_delay_ms} мс. Работа внешнего сервиса не
          проверялась.
        </p>
      )}
    </div>
  );
}

function Upload({ plan, rule, busy, send }: UploadProps) {
  const latest = useRef(0);
  const input = useRef<HTMLInputElement>(null);
  const [sample, setSample] = useState<Measurement>();
  const [error, setError] = useState('');
  const choose = async (file: File | undefined) => {
    const sequence = ++latest.current;
    setSample(undefined);
    setError('');
    if (!file) return;
    if (file.size > 128 * 1024) {
      setError('Выберите файл JSON размером до 128 КБ.');
      return;
    }
    try {
      const content: unknown = JSON.parse(await file.text());
      const value = measurementFile.parse(content);
      if (sequence !== latest.current) return;
      if (JSON.stringify(value.plan) !== JSON.stringify(plan)) {
        setError('Этот замер относится к другому вызову, документу или редакции. Сверьте план.');
        return;
      }
      setSample(value);
    } catch {
      if (sequence === latest.current)
        setError(
          'Не удалось проверить JSON. Нужен результат одного замера в формате сохранённого плана.',
        );
    }
  };
  return (
    <div className="check-upload">
      <Button variant="outline" onClick={() => downloadPlan(plan)}>
        Скачать план JSON
      </Button>
      <details>
        <summary>Как получить замер</summary>
        <p>
          Передайте план оператору испытательного стенда. Для учебного запроса сохраните файл в
          корне проекта и выполните команду. Скрипт создаст новый JSON рядом с планом.
        </p>
        <code>
          uv run --locked --project backend python -m tools.measure_timeout timeout-plan.json
          --delay-ms 250
        </code>
      </details>
      <Button variant="outline" disabled={busy} onClick={() => input.current?.click()}>
        Выбрать результат JSON
      </Button>
      <input
        ref={input}
        hidden
        type="file"
        accept="application/json,.json"
        aria-label="Результат замера JSON"
        disabled={busy}
        onChange={(event) => {
          void choose(event.target.files?.[0]);
          event.target.value = '';
        }}
      />
      {error && <p role="alert">{error}</p>}
      {sample && <Observation sample={sample} />}
      <Button
        disabled={busy || !sample}
        onClick={() => sample && send({ ...rule, measurement: sample })}
      >
        Сохранить замер
      </Button>
    </div>
  );
}

export function TimeoutReport({
  plan,
  current,
  rule,
  ...actions
}: CheckActions & { plan: Report['timeout_plan']; current: boolean; rule: Rule }) {
  if (!plan) return <p role="alert">Не удалось прочитать план замера.</p>;
  const upload = <Upload plan={plan} rule={rule} {...actions} />;
  return (
    <>
      <div className="check-facts">
        <div>
          Тайм-аут по документу<strong>{plan.limit_ms} мс</strong>
        </div>
        <div>
          Вызов
          <strong>
            {plan.caller} → {plan.receiver}
          </strong>
        </div>
      </div>
      {rule.measurement ? (
        <>
          <Observation sample={rule.measurement} />
          <p>
            Проверен один запрос по загруженному результату. Подлинность записи и устойчивость под
            нагрузкой не проверялись.
          </p>
        </>
      ) : (
        <p>Замер отсутствует. План сам по себе не подтверждает выполнение требования.</p>
      )}
      {current &&
        (rule.measurement ? (
          <details className="check-repeat" aria-label="Повторный замер">
            <summary>Повторить замер</summary>
            {upload}
          </details>
        ) : (
          upload
        ))}
    </>
  );
}
