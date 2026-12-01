# PR 31: финальная UX-полировка схем

> **For agentic workers:** use superpowers:executing-plans; выполнять адресные проверки.

**Goal:** удобный просмотр исторических схем в обычном чате.

**Architecture:** сохранить DiagramCard и native dialog. Типизированный индекс
message ID управляет заменой текста карточкой. Точные pins и digest доступны
в раскрываемых сведениях; изображение и скачивание используют прежние endpoints.

**Tech Stack:** React, TypeScript, Lucide, Vitest, Playwright.

**Spec:** запрос пользователя к PR 31 от f7d1f1ca4860967cb97fb01dd54225241e71bef3.

## Global Constraints

- Только frontend, без backend/Domain/Git/renderer/storage/HTTP изменений.
- Без миграций, новых библиотек, нового PR и merge.
- Старые записи читаются без перезаписи; согласование не выводится без подтверждения.

## Review Focus

- Похожая техническая фраза в обычном сообщении остаётся видимой.
- Ошибка индекса сохраняет переписку и повтор загрузки.
- Полные pins доступны в деталях; исторические редакции различимы снаружи.
- Zoom ограничен 50–300%, доступен мышью и клавиатурой; Escape возвращает фокус.
- Светлый SVG-холст читаем в Light/Dark/System; просмотр не запускает run/publication.

## Tasks

- [x] Добавить RED-регрессии в chat.test.tsx и diagram.test.tsx: замена старой
  подписи по индексу, краткая редакция, точный provenance, zoom buttons/reset/bounds.
- [x] Изменить messages.tsx, diagram-card.tsx и локальные styles.css; добиться GREEN.
- [x] Обновить diagrams.spec.ts: разворот, zoom мышью/клавиатурой, focus/scroll,
  полные SHA в деталях, разные исторические подписи, отсутствие повторного текста.
  Проверить прежние downloads, темы и отсутствие run/publication при просмотре.
- [x] Запустить frontend static, адресные Vitest и реальный Playwright;
  заменить docs/technical/evidence/stage5-chat.png браузерным снимком.
- [ ] Обновить CHANGELOG и контракт UX, review, commit/push существующей ветки;
  обновить PR и дождаться зелёного обязательного CI на окончательном SHA.

## Progress

- PR head и чистый checkout подтверждены: f7d1f1ca4860967cb97fb01dd54225241e71bef3.
- Выбраны локальные правки существующих компонентов, диапазон 50–300% и reset 100%.

- RED: две регрессии подписи и две краткого provenance воспроизведены на исходном UI.
- GREEN: 25 адресных / 138 полных Vitest; покрытие строк 93,91%.
- ESLint, Prettier, TypeScript, production build, Markdown passed.
- Реальный Chromium/PostgreSQL/Git/PlantUML: адресный Playwright passed;
  downloads, история, zoom/scroll/focus, темы и axe проверены. Run отсутствуют,
  Git HEAD не изменён просмотром, POST в fake LLM отсутствуют.
- Браузер выявил и подтвердил исправления Tab-границ диалога и семантики
  повторных исторических изображений; карточки используют figure с редакцией.
- Независимое read-only ревью: без замечаний. CA, permissions и proxy healthcheck
  для Cloud проверялись временными build/runtime файлами вне commit.
- Итоговый SHA, ссылка на обязательный CI и результат интеграции фиксируются в PR 31.
