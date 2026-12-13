# Логи адресных проверок

Красные логи — ожидаемая ошибка до исправления либо обратная мутация, а не
неудачные финальные проверки. Все временные изменения восстановлены.

| Проверка | Красный результат | Зелёный результат |
| --- | --- | --- |
| Исходный unknown dependent requirement | [отключён guard](unknown-dependent-red.log) | [guard восстановлен](unknown-dependent-green.log) |
| Явный primary inventory | [поле отсутствует](primary-ids-red.log) | [точные aliases](primary-ids-green.log) |
| Поздний parsed stealing focus | [ошибка](source-focus-red.log) | [последняя версия](source-focus-final.log) |
| Повторное центрирование | [обратная мутация](scroll-red-mutation.log) | [восстановленная прокрутка](scroll-green.log) |
| Source review ID selection | [старый ответ](source-selection-red.log) | [аутентичное связывание](source-selection-green.log) |

[17 PostgreSQL recovery/upgrade](latest-upgrade-recovery.log),
[полный backend-static](final8-static.log),
[два существенных E2E](latest-ui-e2e-fixed.log).
Окончательные общие CI-счётчики и SHA приведены в [testing.md](../testing.md).
