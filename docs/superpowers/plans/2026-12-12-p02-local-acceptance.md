# P02: доработка PR №78 и локальная приёмка

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** исправить кеширование, неявный fake и изменяющий GET; проверить P02
с настоящей Gemini на изолированном локальном стенде.

**Architecture:** зависимости Docker устанавливаются до исходников. Подготовка
репозитория остаётся явной операцией Application при startup/POST; GET читает
SQL-готовность и Git refs. Launcher и production-конфигурация требуют явного
согласованного профиля; ошибки провайдера не меняют его.

**Tech Stack:** Python 3.13, uv 0.13.9, PostgreSQL 17, Git, Bash, Docker,
React, Node 26.13.1, pnpm 12.21.0, Playwright, Gemini OpenAI-compatible API.

**Spec:** [P02](../../technical/pilot/02-setup.md),
[приёмка](../../technical/pilot/acceptance.md),
[K1–K10](../../technical/pilot/release.md) и задание пользователя к PR №78.

## Global Constraints

- Существующая ветка `codex/p02-first-task`; новый PR и merge запрещены.
- `.env` пользователя и чужие Docker-ресурсы сохраняются; ключ не выводится.
- Не менять checkpoint-контракты, P03 и предметные алгоритмы анализа.
- Регрессии сначала воспроизводятся; CI — обязательный барьер перед merge.
- Автоматизированный проход B не закрывает весь P01 и человеческую приёмку.

## Review Focus

- Частичный/несогласованный профиль: отказ до запуска, без утечки ключа.
- Ошибка внешнего API: видимая ошибка, профиль остаётся external.
- GET до startup и после потери Git: отсутствие SQL/Git-записей и блокировок.
- Прерванный seed/SQL acknowledgement: безопасный повтор, прежние refs.
- Изменение только Python-кода: слой сторонних зависимостей остаётся CACHED.

## Task 1: Docker

**Files:** `backend/Dockerfile`, проверка `frontend/Dockerfile`.
**Interfaces:** production/test stages и build secret `proxy_ca` сохраняются.

- [x] Измерить исходную сборку и размер образа на отдельном BuildKit.
- [x] Установить locked зависимости через `--no-install-project` до `COPY src`.
- [x] Проверить cold/no-change/source-change сборки, размеры и build logs.

## Task 2: явный профиль

**Files:** `start.sh`, `docker-compose.yml`,
`backend/src/solution_architect_ai/config/{models,settings}.py`,
`tools/quality_runtime.py`, связанные unit-тесты.
**Interfaces:** `start|update` валидируют профиль; `configure` скрывает ключ;
CI выбирает `connection_mode=fake` явно.

- [x] Добавить падающие проверки отсутствующих полей и несовпадения режима.
- [x] Убрать fallback Compose, валидировать профиль до `compose up`.
- [x] Проверить явный fake, внешний профиль, сохранение `.env`, ошибки API.

## Task 3: чтение готовности

**Files:** `application/services/workspace_publication_service.py`,
`application/internal/architecture/publication/provisioning.py`, `di/main.py`,
`backend/tests/integration/test_clean_installation.py`.
**Interfaces:** `list_projects() -> list[ProjectSummary]` остаётся read-only;
`prepare_projects() -> None` вызывается startup; `create_task` готовит под lock.

- [x] Воспроизвести SQL-запись/захват lock и повторное чтение модели через GET.
- [x] Отделить подготовку от статуса; сохранить диагностику потерянного Git.
- [x] Проверить HTTP GET с read-only SQL, неизменность Git и истории,
  параллельные первые задачи, сбои seed/ack и восстановление.

## Task 4: локальная техническая приёмка

**Files:** `docs/technical/evidence/pilot-P02/local-2026-12-12/`,
`frontend/e2e/clean-installation.spec.ts` при необходимости регрессии UI.
**Interfaces:** отдельные Compose project/volumes/BuildKit, штатные HTTP/UI.

- [x] Записать ОС/WSL2/оборудование/версии и доступность Gemini из контейнера.
- [x] Холодная сборка без подготовленного build cache; запуск по инструкции.
- [x] Кнопка проверки чата/JSON, первая задача, исходный B, реальный анализ.
- [x] Сверить первую цитату с оригиналом и время до полезного результата.
- [x] Вторая задача, изоляция, stop/start/update и сохранность SQL/files/Git.
- [x] Скриншоты и обезличенные времена/ошибки; K1 технический отдельно от человека.

## Task 5: завершение существующего PR

**Files:** `НАЧНИТЕ-ЗДЕСЬ.md`, roadmap, карточка P02, evidence README,
`CHANGELOG.md`, описание PR №78.
**Interfaces:** только подтверждённые статусы и ссылки на свидетельства.

- [x] Адресные unit/integration/E2E и архитектурный backend-static.
- [x] Независимое read-only ревью итоговых изменений; исправить блокеры.
- Commit/push и все mandatory jobs CI фиксируются на итоговом HEAD в PR #78;
  статус не дублируется заранее в этом плане.
- Итоговый checklist, измерения, ограничения и рекомендация публикуются
  в существующем PR #78 после CI; merge выполняет только пользователь.

## Свидетельства выполнения

[Локальный технический протокол](../../technical/evidence/pilot-P02/local-2026-12-12/README.md).
Исполняемый код 39d72f0; карточка P02 различает технический результат
и открытую человеческую приёмку. Независимое ревью выявило четыре
подтверждённых замечания; они исправлены с RED/GREEN регрессиями.
