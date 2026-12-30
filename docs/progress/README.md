# Контрольные точки SignalLab

Актуальная ветка audit/T12-revision. См. [аудит](T12-independent-audit.md) и [запуск](T14-revision-01.md). Ветка по умолчанию содержит только T01.

Для каждого этапа создавать отдельный отчёт в этой папке, указывать исходный SHA, ветку, проверенные команды и ограничения. Отправлять с кодом и сверять вершину с GitHub. При повторном аудите сохранить предыдущий отчёт и добавить новый файл.

| Этап | Контрольная точка |
|---|---|
| [T01](T01.md) | [`3dd81cc55`](https://github.com/D1ma4ka/CryptoTrader/commit/3dd81cc553d501d93252b1e546254df82a4e993c) · `task/T01-time-guard` |
| [T02](T02.md) | [`1198a70cd`](https://github.com/D1ma4ka/CryptoTrader/commit/1198a70cd16cf6745fa007b05d5a5cfc386d9b26) · `task/T02-market-history` |
| [T03](T03.md) | [`892911199`](https://github.com/D1ma4ka/CryptoTrader/commit/892911199325089b0a0abc25a82fd4ac8ab91435) · `task/T03-news-sources` |
| [T04](T04.md) | [`3f82d2313`](https://github.com/D1ma4ka/CryptoTrader/commit/3f82d23135fe398cb581602aa71a9c3764db6537) · `task/T04-virtual-broker` |
| [T05](T05.md) | [`0fe7f8a6b`](https://github.com/D1ma4ka/CryptoTrader/commit/0fe7f8a6b9d7837c1aa57a0648ed15dd5b783377) · `task/T05-features-labels` |
| [T06](T06.md) | [`c7b939a1f`](https://github.com/D1ma4ka/CryptoTrader/commit/c7b939a1f7a202d711ee8f07da659d93d348abd4) · `task/T06-baselines` |
| [T07](T07.md) | [`5ae29e923`](https://github.com/D1ma4ka/CryptoTrader/commit/5ae29e923ccdfaf9ce8c42163f70d4570d15893a) · `task/T07-price-model` |
| [T08](T08.md) | [`19b68dd74`](https://github.com/D1ma4ka/CryptoTrader/commit/19b68dd74e586d2b465358e41aaf045887a5fdf8) · `task/T08-news-ablation` |
| [T09](T09.md) | [`0ffdeb0c2`](https://github.com/D1ma4ka/CryptoTrader/commit/0ffdeb0c2de68a6d19e490dab5fe0a3e0f0362a9) · `task/T09-paper-stream` |
| [T10](T10.md) | [`dd9bed3d9`](https://github.com/D1ma4ka/CryptoTrader/commit/dd9bed3d9e841f197884a3a9cbadd4264bb120a6) · `task/T10-dashboard` |
| [T11](T11.md) | [`a5681c23f`](https://github.com/D1ma4ka/CryptoTrader/commit/a5681c23f9e25cbf80916d9db0185be3376533a8) · `task/T11-local-api` |
| [T12](T12.md) | [`5167f8fd2`](https://github.com/D1ma4ka/CryptoTrader/commit/5167f8fd217640b313632aa1867d2f806135f476) · `task/T12-audit-prep` |
| [T13](T13.md) | Закрыто до отдельного решения владельца |
| [T14](T14.md) | Подготовка упаковки, без наблюдения |

## [T02-revision-01](T02-revision-01.md) · audit/T12-revision · 4a4a062

Проверить восстановление T09 после сетевого сбоя.

## [T09-revision-01](T09-revision-01.md) · audit/T12-revision · 6321667

Проверить отображение виртуальных исполнений и расходов в T11.

## [T11-revision-01](T11-revision-01.md) · audit/T12-revision · 4471fc2

Сверить отрицательные контроли T12 и записать отдельный манифест.

## [T03-T08-revision-01](T03-T08-revision-01.md) · audit/T12-revision · d8857a6

Расширить T12 проверкой сквозного переобучения при изменении будущего.

## [T12-independent-audit](T12-independent-audit.md) · audit/T12-revision · 3ec584e

Проверить упакованный запуск T14 без включения доступа к T13.

## [T14-revision-01](T14-revision-01.md) · audit/T12-revision · b4d0b17

На чистом Mac проверить ZIP, затем Market.command в пределах января 2025 — июня 2026 и происхождение данных. При запрете сети остановить сетевой этап. Синтетические веса не использовать для реального потока.
