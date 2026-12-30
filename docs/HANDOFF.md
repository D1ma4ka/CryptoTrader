# Передача SignalLab · audit/T12-revision

Актуальная ветка [audit/T12-revision](https://github.com/D1ma4ka/CryptoTrader/tree/audit/T12-revision). Сверить HEAD с origin. [Аудит](progress/T12-independent-audit.md) · [Упаковка](progress/T14-revision-01.md). Проверять scripts/audit.py по docs/audit/T12-revision-01.json. Исходный манифест сохранён для сверки старой версии.

Следующая работа — на Mac проверить установку из ZIP, Market.command и реальные правила, зафиксировать происхождение разрешённых данных. Не смешивать источники и не подключать синтетические веса к потоку. Защищённое окно закрыто, T13 не разрешён.

## Предыдущая передача · T14

Репозиторий D1ma4ka/CryptoTrader. [Последний отчёт](progress/T14.md) · [все этапы](PROGRESS.md) · [протокол](EXPERIMENT.md).

Ветка `task/T14-packaging-prep`. Код `a5aea7c3fb4e23695574d4ad18b96e3166329048`. Сверить итоговый SHA с origin. Ветка по умолчанию осталась на T01.

Binance в Cloud возвращает 403, исторические статусы и доступность новостей не доказаны. Не смешивать демо и рынок. Защищённое окно закрыто, декабрь не независим. Только виртуальные операции.

Продолжать с независимой проверки T12 в новой сессии от этой вершины. См. docs/progress/README.md. T13 требует отдельной команды после аудита.

## [T02-revision-01](progress/T02-revision-01.md) · audit/T12-revision · 4a4a062

Проверить восстановление T09 после сетевого сбоя.

## [T09-revision-01](progress/T09-revision-01.md) · audit/T12-revision · 6321667

Проверить отображение виртуальных исполнений и расходов в T11.

## [T11-revision-01](progress/T11-revision-01.md) · audit/T12-revision · 4471fc2

Сверить отрицательные контроли T12 и записать отдельный манифест.

## [T03-T08-revision-01](progress/T03-T08-revision-01.md) · audit/T12-revision · d8857a6

Расширить T12 проверкой сквозного переобучения при изменении будущего.

## [T12-independent-audit](progress/T12-independent-audit.md) · audit/T12-revision · 3ec584e

Проверить упакованный запуск T14 без включения доступа к T13.

## [T14-revision-01](progress/T14-revision-01.md) · audit/T12-revision · b4d0b17

На чистом Mac проверить ZIP, затем Market.command в пределах января 2025 — июня 2026 и происхождение данных. При запрете сети остановить сетевой этап. Синтетические веса не использовать для реального потока.
