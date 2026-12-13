# Независимый code review 8e50999

**Request changes: CR10 Important/P2.** Поздний parsed API response в VersionViewer безусловно фокусирует выбранный source article. Если пользователь во время загрузки уже сфокусировал «Вернуться к требованию», его фокус перехватывается. Reviewer независимо воспроизвёл это на production component с задержкой только внешнего API: [red log](head8e50999-late-focus.log). Исправление activeElement пока вне reviewed SHA.

CR01–09 остаются закрытыми. CR09 теперь воспроизводится исправленным measure-context: реальный reserve256,27 окон до/после, все189 source fragments и55 requirement IDs. CR07:5/5 multi-document windows с текущим answer. Четыре legacy prompt hashes и два старых schema hashes совпадают; точная совместимость P03 сохранена.

В новых inventory/fixture изменениях weakening не найден. requirements-4 требует явного administrative inventory; missing/unknown coverage — SCHEMA_INVALID с сохранённым payload. Полный markdown независимо даёт45 точных substantive records и17 administrative fragments; все current windows проходят настоящий validator. Новый(code,quote) ключ и строгие45 assertions сохраняют сверку каждого record. Это тест контракта, не семантики fake.

Проверено: **82 backend +35 UI tests passed**, ещё1 отдельный regression намеренно red на CR10. git diff --check чистый. Full suite и платных вызовов reviewer не было; основной worktree не менялся.

Семантика отдельно: [primary7](semantic-review-primary7-ABC.md),13/16 узкого покрытия, P04 не готов. Ответы24/warehouse сохранены корректно, но ложный expiry blocker оставляет resume409.

[Machine JSON](code-review-8e50999.json). Последующие8750 и tiny UI commit этим отчётом не покрыты.
