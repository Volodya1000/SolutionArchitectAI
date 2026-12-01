# PR 31: адресные границы генерации диаграмм

> **For agentic workers:** use superpowers:executing-plans; проверять адресные изменения до расширенной приёмки.

**Goal:** выполнить замечания пользователя к PR 31 без нового функционального этапа.

**Architecture:** Application проверяет снимок и права, вызывает `DiagramGenerator`
и передаёт типизированный результат хранилищу. Infrastructure формирует закрытый
PlantUML, вызывает переиспользуемый HTTP renderer и очищает SVG чистыми функциями.
Текущий persistence adapter явно принимает только UTF-8 puml/SVG; JSON и данные
существующих записей сохраняются. Frontend использует индекс message IDs.

**Spec:** запрос пользователя; `docs/technical/backend-architecture.md`,
`docs/technical/architecture-diagrams.md`, `AGENTS.md`.

**Tech Stack:** Python Domain, Pydantic, PostgreSQL/Git, httpx, React/TypeScript/Zod.

## Global Constraints

- Только PlantUML, без нового media storage, plugin discovery и изменения Git-протокола.
- Не менять JSON-значения enum и сохранённые puml/SVG; не выполнять merge.
- Один APP HTTP client с отдельными сетевыми настройками PlantUML.
- Сохранять task/workspace/repository scope, immutable pins и атомарный replay.

## Review Focus

- Размер исходника проверяется вместе с полной source identity.
- Node/edge enum не взаимозаменяемы, старый JSON продолжает читаться.
- Другое содержимое сообщения не скрывает карточку; похожий текст её не создаёт.
- Base main с чужим TaskArchitectureScope не становится доступным.
- Sanitizer сохраняет подписи/состав и удаляет активное содержимое.

## Tasks

- [x] Добавить тесты новых границ: enum/JSON, generator identity/digests/лимиты,
  индекс сообщений и допустимый/чужой base main. Запустить и зафиксировать RED.
- [x] Ввести минимальные outbound identity/artifact/result и `DiagramGenerator`;
  перенести PlantUML projection в rendering, отделить SVG sanitization от HTTP.
  Сохранить исходный документ побайтно для прежних входов; запустить unit/component.
- [x] Адаптировать DiagramService и точное SVG-хранилище; улучшить имена,
  собрать history/draft из единого авторизованного task context, добавить base choice.
- [x] Исправить frontend index; сохранить простой DiagramCard, если выделение
  image viewer не даёт текущего повторного использования.
- [x] Перегенерировать OpenAPI/TS/Zod, выполнить static/frontend checks,
  PostgreSQL/Git/real PlantUML integration и 36 browser scenarios.
- [ ] Обновить контракт/CHANGELOG, review, commit/push в PR 31; дождаться verify CI.

## Progress

- Baseline: SHA cab0aa5; 8 существующих unit/component tests passed.
- Решение: отдельные typed bytes artifacts с MIME/format, без миграции SVG storage.
- Проверены 32 backend unit/component, 27 адресных PostgreSQL/Git/PlantUML/chat
  integration и 135 Vitest; static и API contracts passed.
- Независимое ревью: исправлены три замечания с RED→GREEN: недоступная optional
  Git-база не скрывает draft choices, подпись генерации base SHA остаётся прежней,
  публичное чтение отдаёт SVG bytes вместо исходящего adapter DTO. Все пять
  адресных diagram integration tests прошли после исправлений.
- Браузерная приёмка: 36/36 и restart/failure smoke passed в изолированном
  runtime с реальными PostgreSQL/Git/PlantUML. Для Cloud использованы временные
  CA mounts и loopback healthcheck без proxy; конфигурация проекта не менялась.
- Обнаруженный CI security defect: cross-spawn 7.0.6 / GHSA-ghv9-86vm-4v8m.
  Минимальный override 7.1.0 и lockfile; frontend audit RED→GREEN, API contracts
  по-прежнему совпадают. Окончательный SHA и verify CI фиксируются в PR.
