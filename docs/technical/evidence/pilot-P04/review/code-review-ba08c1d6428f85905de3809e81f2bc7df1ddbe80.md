# Независимое code review ba08c1d6428f85905de3809e81f2bc7df1ddbe80

CR07 иCR08 **закрыты**. Каждый из5 независимо построенных multi-document answer windows получает текущие Q/decision; финальный render использует тот же compact helper, что и измерение.42 targeted backend tests прошли. Старые CR01–CR06 остаются закрытыми; P03 pinned path в просмотренном diff сохранён.

Реальные A4 данные55 candidates/189 fragments теперь планируются успешно в **27 windows** с service_tokens256 и полным primary coverage, без model calls. Verified цитаты заменяются точными offset references только когда это короче; unverified claims и отличающиеся original_text сохраняются.

Остаётся **CR09, Important/P2, evidence only**: measure-context.py создаёт профиль с reserve0, в то время как сохранённые реальные records имеют256. Поэтому его23 windows не соответствуют production-профилю. Нужно брать все поля сохранённого run.model_profile и обновить measurement, сохранив production budget.

Новых дефектов production-кода в проверенных исправлениях не обнаружено. Это не approval готовности P04: [final6](semantic-review-final6-ABC.md) отрицательная. Optional inventory field на этом HEAD приводит к честному failed A, а reporting integration fixture требует точного расширения45 source-backed records, [контракт](reporting-fixture-contract-review.md). Последующие правки required/admin-kind ещё не проверены.

Машинный отчёт: [JSON](code-review-ba08c1d6428f85905de3809e81f2bc7df1ddbe80.json). Сохранённые независимые diagnostics: headba08-A-window-measurement.json иheadba08-answer-windows.json. Полная suite иплатные LLM-вызовы reviewer не выполнялись; основной worktree не менялся.
