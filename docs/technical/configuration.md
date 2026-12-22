# Конфигурация и секреты

[Навигация](README.md) · [Развёртывание](deployment.md) · [Structured output](structured-output.md)

## Один корневой Settings

Единственный `Settings(BaseSettings)` централизованно загружает и валидирует конфигурацию один раз в composition root. Вложенные AppSettings, DatabaseSettings, LLMSettings, RetryConfig, GitSettings и StorageSettings — обычные Pydantic BaseModel, не независимые BaseSettings. Use cases получают только необходимые параметры, Domain не читает Settings, env или файлы.

Один набор параметров имеет одного владельца. Суффикс `Env` используем для групп чувствительных полей из окружения/секретного источника: например, DatabaseEnv содержит пароль, DatabaseSettings — адрес/имя БД/пул. Сами Env также BaseModel. Если секрет один и отдельная группа не улучшает ясность, достаточно SecretStr внутри раздела; не дублируем DSN и его составляющие. Суффикс не защищает данные.

## Файлы и источники

| Файл/источник | Содержимое и политика |
| --- | --- |
| `.env` в корне | Локальная конфигурация разработчика, игнорируется Git |
| `.env.test` в корне | Только безопасные тестовые значения, игнорируется Git; тесты также используют явные overrides |
| `.env.example` в корне | Единственный документированный dotenv-образец с безопасными значениями и пояснениями; никогда не загружается автоматически |
| `config/app.yaml` | Один необязательный несекретный файл: профили/aliases моделей, параметры генерации, RetryConfig, context budget и concurrency |
| Окружение процесса | Адреса БД/LLM/storage, пути Git, режим, разрешённые overrides поведения и секреты |
| Секретный источник платформы | Production password/key; минимальные права, без действующих значений в Git, Dockerfile, build args или образах |

Bootstrap до создания Settings явно выбирает режим и абсолютный config root. Development выбирает `.env`, test — `.env.test` или отсутствие dotenv с overrides, production — `env_file=None`. Файл разработчика в test/CI не читается. Не создаём дополнительные dotenv по компонентам или YAML overlays. Frontend использует относительный `/api`, backend dotenv ему не передаётся; Vite-переменные публичны и не содержат ключей.

## Приоритет загрузки

Для локального MVP: явные init overrides → process env → выбранный dotenv → один YAML → defaults. Раньше переданный source имеет больший приоритет. `SAA_` — префикс, `__` — разделитель вложенных полей. Это политика корневого Settings, а не нескольких загрузчиков.

## Провайдеры в локальном интерфейсе

В локальном Compose откройте «Настройки моделей» → «Добавить провайдера».
Укажите название, базовый HTTPS URL (например, `https://api.openai.com/v1`) и ключ.
Введите идентификатор вручную или нажмите «Загрузить модели». По этой команде
сервер отправит ключ указанному провайдеру для запроса `GET /models` относительно
базового URL. Редиректы отключены. Сохраняется только выбранная модель. Наличие
в списке не гарантирует поддержку чата. Сервер должен поддерживать Chat Completions
с потоковыми ответами и JSON в тексте. Суффикс `/chat/completions` добавляет клиент.
При сохранении провайдер не вызывается. В карточке выбранного профиля доступна
отдельная проверка подключения с двумя короткими запросами.

«Использовать» и затем «Сменить модель» меняют подключение всего рабочего пространства.
Сервер кратко перезапускается. Дождитесь окончания текущих операций.
В других вкладках после смены обновите страницу. Перед отправкой документов
проверьте получателя. Для возврата используйте «Исходный профиль сервера».
Удалить можно только неактивный профиль, созданный через интерфейс.

Дополнительные профили используют бюджеты исходной конфигурации и режим `json_text`.
При выборе модели проверьте совместимость этих лимитов. Сохранение профиля
не меняет `.env`. Локальные HTTP-адреса по-прежнему задаются через конфигурацию сервера.

Управление предназначено для доверенной однопользовательской машины с привязкой
Compose к loopback и правом записи. Оно не заменяет аутентификацию. Не публикуйте
этот интерфейс через внешний прокси. Реестр дополнительных профилей в
`/data/providers/providers.json` тома `provider-data` зашифрован с помощью Fernet.
Локальный ключ создаётся при первой записи в отдельном томе `provider-keys`
по пути `/data/provider-keys/provider.key`. При первом запуске со старым открытым
реестром сервер проверяет его и атомарно заменяет зашифрованной версией.
Старые резервные копии и `.env` остаются в прежнем формате.

Для восстановления необходимы оба тома. Храните их резервные копии отдельно.
При утрате ключа расшифровать реестр невозможно. При ошибке чтения приложение
не перезаписывает зашифрованный реестр. Доступ к обоим томам, Docker или процессу
сервера позволяет прочитать ключи.
Ключи не включаются в ответы API и экспорт задачи. Для отзыва ключа используйте
кабинет провайдера.

## Действующие бюджеты LLM

Реализованный контракт `LLMSettings` различает входной cap, максимальный выход и
общее окно. `shared_context=true` резервирует выход внутри `context_window`;
`false` оставляет независимые лимиты. `service_tokens` вычитается из доступного
входа; схема, prompt и повторы дополнительно измеряются перед вызовом.
`input_limit` может ограничить рабочий вход ниже возможностей провайдера.
Значения берутся из документации/metadata конкретного endpoint и проверяются
на выбранной версии модели. По одному имени модели лимиты не угадываются.

| Параметр | Локальный профиль `config/app.yaml` | Проверенная Gemini 3.1 Flash Lite |
| --- | ---: | ---: |
| `context_window` | 12288 | 1048576 |
| `input_limit` | `null` | 131072 (рабочий cap) |
| `shared_context` | `true` | `false` |
| `output_limit` | 6912 | 65536 |
| `service_tokens` | 256 | 512 |
| `response_expansion` | 2.0 | 2.0 |
| `structured_mode` | `native_json_schema` | `json_text` |
| `approximate_chars_per_token` | 2.0 | 2.0 |

Для стенда [P04](evidence/pilot-P04/large-context/preflight.json) действуют
более узкие рабочие лимиты. В профиле Gemini из таблицы задают
`input_limit=32768` и `output_limit=16384`. При `shared_context=false` после
резерва 512 остаётся 32 256 на запрос со схемой и коррекциями.
API `v1beta/models/gemini-3.1-flash-lite` 13 декабря 2026 подтвердил пределы
1 048 576 и 65 536 для версии `3.1-flash-lite-05-2026`. Приложение обращается
к совместимому endpoint `v1beta/openai/` в режиме `json_text`.
Для обычного запуска PR-B после `./start.sh configure` с Gemini добавьте
строки из корневого `pilot.env.example` в приватный `.env` (замените уже
существующие одноимённые ключи). Затем выполните `./start.sh update`.
Compose передаёт этот же профиль backend: окно 1048576, input cap 32768,
output 16384, резерв 512, shared_context=false, structured_mode=json_text;
эффективный вход — 32256 токенов. Проверка размера включает prompt и схему
и остаётся включённой. Локальный `config/app.yaml` сохранён отдельно.
При доказанном переполнении этого сценария владелец разрешил cap 49152/65536
в пределах metadata endpoint; это не автоматическое изменение по имени модели.

Профиль выбирает стенд через настройки приложения. Выбор модели Codex на него
не влияет.

Локальный профиль требует соответствующего окна vLLM; настройки малой модели
не распространяются на облако. При другой модели или ином deployment сначала
проверяют её лимиты и поддержку схемы. Все потребители используют единый профиль;
узкие агенты могут дополнительно ограничить свой выход (например, заголовок чата).

Для используемого Gemini endpoint на 2026-12-11 API сообщил вход 1 048 576 и
выход 65 536. Рекомендуемая начальная эксплуатационная настройка проверена
на двух документах проекта; при необходимости cap можно повысить в пределах API,
проверяя полноту результата и расход. Документы использовали около 6K/11K входных
токенов: качество полностью заполненного окна 128K этим не проверено.
В действующем `config/app.yaml` заменяют
раздел `llm` либо задают соответствующие `SAA_LLM__...` overrides:

```yaml
llm:
  base_url: https://generativelanguage.googleapis.com/v1beta/openai/
  model: gemini-3.1-flash-lite
  context_window: 1048576
  input_limit: 131072
  shared_context: false
  output_limit: 65536
  service_tokens: 512
  response_expansion: 2.0
  structured_mode: json_text
  temperature: 0.2
  approximate_chars_per_token: 2.0
  tokenizer_encoding: null
  concurrency: 1
  retry:
    network_retries: 1
    validation_retries: 1
    max_total_requests: 4
    deadline_seconds: 1800
    request_timeout_seconds: 600
```

Ключ передают через `SAA_LLM__API_KEY`, не через Git/YAML. Четыре запроса — лимит
ограниченного сценария; для задания с несколькими окнами число запросов задают
по числу частей и разрешённых повторов. Сам выход 65 536 не означает обязательное
потребление этих токенов. Ответ с `finish_reason=length` не принимается завершённым.

На этом Gemini endpoint native schema текущего extraction получила HTTP 400
«too many states for serving». JSON text сохраняет полную локальную валидацию
той же схемы. Это настройка проверенного endpoint, а не запрет native mode
для других моделей. Gemini counter остаётся приблизительным: `tokenizer_encoding`
задают только при известной совместимой encoding, не подставляют OpenAI tokenizer.
Подсчёт текста через encoding точен для текста, framing/schema остаются оценкой.
`response_expansion` также является оценкой, а не гарантией полного ответа.

[Решение и ограничения](adr/0001-document-context.md) ·
[Запись двух production-вызовов](../../experiments/document_context/practical/README.md).

## Проект расширенной конфигурации

Ниже небольшой целостный пример будущего контракта; это документация, не реализация конфигурационного модуля. Bootstrap передаёт `_env_file` абсолютным путём или None; YAML-путь ниже задаётся относительно явного рабочего config root.

```python
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict, YamlConfigSettingsSource

class ConfigSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

class RetryConfig(ConfigSection):
    network_retries: int = Field(default=1, ge=0)
    validation_retries: int = Field(default=1, ge=0)
    max_total_requests: int = Field(default=3, ge=1)

class AppSettings(ConfigSection):
    concurrency: int = Field(default=2, ge=1)

class DatabaseEnv(ConfigSection):
    password: SecretStr = Field(repr=False)

class DatabaseSettings(ConfigSection):
    host: str = "localhost"
    database: str = "solution_architect"
    credentials: DatabaseEnv

class LLMSettings(ConfigSection):
    base_url: str = "http://vllm:8000/v1"
    model: str
    api_key: SecretStr | None = Field(default=None, repr=False)
    retry: RetryConfig = Field(default_factory=RetryConfig)

class GitSettings(ConfigSection):
    root: str = "data/git"

class StorageSettings(ConfigSection):
    backend: str = "local"
    root: str = "data/files"

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SAA_", env_nested_delimiter="__", extra="forbid",
        yaml_file="config/app.yaml", hide_input_in_errors=True,
    )
    app: AppSettings = Field(default_factory=AppSettings)
    database: DatabaseSettings
    llm: LLMSettings
    git: GitSettings = Field(default_factory=GitSettings)
    storage: StorageSettings = Field(default_factory=StorageSettings)

    @classmethod
    def settings_customise_sources(cls, settings_cls, init_settings,
                                   env_settings, dotenv_settings, file_secret_settings):
        return (init_settings, env_settings, dotenv_settings,
                YamlConfigSettingsSource(settings_cls))
```

YAML использует те же корневые ключи (`app`, `llm` и т. д.), а не другой namespace. Например, `llm: {model: local-model, retry: {max_total_requests: 3}}`; `SAA_LLM__RETRY__MAX_TOTAL_REQUESTS=4` переопределяет только это поле, остальные поступают из нижних источников. Пароль: `SAA_DATABASE__CREDENTIALS__PASSWORD`. Пример показывает часть RetryConfig; полный контракт ниже обязателен при реализации. Ключи и пароль в YAML запрещены.

Пример использует env для секретов. Если deployment требует mounted secret files, подключается стандартный NestedSecretsSettingsSource с явными вложенными именами и тестом совместимой версии Pydantic Settings, а не самописный универсальный loader. Bootstrap production запрещает init-секреты и dotenv; одновременное определение одного секрета в файле и env — ошибка. Этот дополнительный source имеет приоритет над env. Не объявляем обычный file_secret_settings поддержкой вложенных secret fields без проверки.

Один безопасный YAML loader должен отклонять дубликаты/произвольные tags; неизвестные поля валидируются в каждом выбранном источнике до merge, чтобы override не скрывал опечатки. Предпочитаем стандартные sources и небольшой контроль схемы файла, не универсальную систему конфигураций. Преднамеренно указанный отсутствующий/повреждённый файл останавливает старт; необязательный YAML может отсутствовать. Списки заменяются целиком, вложенные словари объединяются по полям; эти приоритеты и обработка ошибок проверяются integration-тестом на зафиксированной версии библиотеки. Неизвестные системные env игнорируются; допустимые SAA overrides документируются в единственном образце.

## Валидация и защита секретов

При старте проверяются положительные лимиты, URL без credentials/query secrets, роли и aliases моделей, capabilities/параметры, общий token/deadline/retry budget, доступ к DB/Git/files. Health check не вызывает LLM. Init/secret overrides и источник режима выбираются до чтения конфигурации; YAML не может изменить политику собственной загрузки.

SecretStr маскирует стандартный вывод, но не шифрует значение и не защищает произвольный dump. Запрещены секреты в логах, repr, traces, config fingerprints и сообщениях об ошибках; наружу выходит только безопасное резюме/пути полей. Redaction тестируется на validation errors и SDK-ошибках. Реальные ключи не попадают в fixtures и Git. Production secret manager выбирается с платформой; Compose file mounts не являются зашифрованным vault.

Настройки применяются рестартом; run сохраняет несекретный effective config digest. В config fingerprint не входят секреты. Профили LLM и YAML приложения не являются моделью проектируемой архитектуры.

## Профили локальных LLM

`SAA_LLM__TRUST_ENV` — типизированный boolean, по умолчанию `false`.
При `true` общие HTTPX-клиенты chat и structured output читают proxy и CA
окружения (`HTTP_PROXY`, `HTTPS_PROXY`, `NO_PROXY`, `SSL_CERT_FILE`, `SSL_CERT_DIR`
и поддерживаемые HTTPX lowercase-варианты proxy). Это транспортная настройка,
исключённая из сохраняемого профиля генерации. Облачная сборка и runtime
описаны в [deployment.md](deployment.md#codex-cloud-с-proxy-и-ca).

Для локального запуска с реальной моделью `docker-compose.yml` дополняется `docker-compose.vllm.yml`: vLLM обслуживает локальную модель в той же Docker-сети. Backend использует `http://vllm:8000/v1`; имя модели и URL задаются профилем, без изменения кода агентов. Внешний LLM API-ключ не обязателен. Если OpenAI SDK требует непустое поле key, задаётся локальное служебное значение, которое не является ключом внешнего провайдера. Основной Compose не скачивает веса. Кэш весов сохраняется; первая загрузка и офлайновый запуск описаны в [deployment.md](deployment.md#локальные-модели). Вызовы идут через `langchain-openai` и `langchain-core` за application-портом; полный `langchain` и LLM proxy не обязательны.
Профиль подключения задаёт base_url, adapter identifier, model identifier и ссылку на необязательный API key. Профиль модели содержит context_window, output_limit, temperature (если поддерживается), request_timeout, RetryConfig, concurrency и capabilities: streaming, JSON schema subset/strictness, JSON-text mode, cancellation semantics, tokenizer/counting strategy. Значения не выводятся только из имени модели. По ролям задаются aliases этих профилей.

Смена модели или другого поддерживаемого endpoint — изменение профиля, не кода агента. Настройка формата результата явно выбирает проверенный `json_schema` или разрешённый JSON-текст с Pydantic; запрещены молчаливое удаление schema, fallback на tool calling или смена модели. Capability mismatch даёт typed failure. До реальных испытаний проверяются поддерживаемая схема, пустой/обрезанный ответ, streaming и отмена на каждом endpoint. Поддержка OpenAI-compatible HTTP не доказывает одинаковой поддержки JSON Schema.

## RetryConfig

Типизированная Pydantic-модель входит во вложенный LLMSettings; значения читаются из несекретного YAML и разрешённых env overrides. Это конфигурация приложения, не архитектурная модель.

| Поле | Семантика |
| --- | --- |
| network_retries | Число дополнительных попыток для временной сети/429/разрешённых 5xx; 0 выключает |
| validation_retries | Число исправлений ответа после проверки (0–6, по умолчанию 1). Ноль выключает исправления. Сохраняются общий предел запросов и срок операции |
| max_total_requests | Общий конечный лимит фактических HTTP-запросов на операцию, включая первую попытку |
| deadline_seconds | Общий бюджет, включая очередь, backoff и все попытки |
| request_timeout_seconds | Лимит одного запроса, не больше остатка deadline |
| backoff_initial / backoff_max / jitter | Ограниченное ожидание, Retry-After учитывается в остатке общего бюджета |
| retryable_errors | Явные классы временных ошибок; auth, forbidden, unknown model/schema/capability, cancellation и истёкший deadline не повторяются |

Числа выбираются по испытаниям, не объявляются требованиями заказчика. Все лимиты конечны; retries неотрицательны, total >= 1, backoff/timeout согласованы. Невалидный ответ не повторяется бесконечно; изменения неподдерживаемой схемы требуют явного решения. После обрезки нельзя молча превысить output limit. Смена модели запрещена без явной команды.

Единственный координатор повторов структурированной генерации — `StructuredOutputGenerator` поверх LangChain/Pydantic. Он ведёт отдельные счётчики классов ошибок и общий request/deadline budget, включая повторную генерацию после Pydantic-ошибки. Встроенные `ChatOpenAI(max_retries=0)`/SDK retries и LangGraph retry policy для LLM-узла не создают независимых циклов; contract test проверяет, что ноль наших повторов означает один HTTP-запрос. При возобновлении run сохраняется остаток общего бюджета. Для обычного streaming транспорт использует тот же бюджет; после уже выданных токенов прозрачный replay запрещён. Смена класса ошибки не сбрасывает общий счётчик.

Интеграционный тест считает исходящие запросы при последовательности network error → invalid JSON → success, при обоих retries=0, исчерпании бюджета и отмене во время backoff. Генерация не охватывает применение или Git commit. После HTTP disconnect запросить operation_id безопаснее, чем запускать всю команду заново.
