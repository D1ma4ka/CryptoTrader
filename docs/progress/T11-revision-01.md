# T11-revision-01 · 2026-12-30 UTC

Ветка audit/T12-revision. База f772e67d41b6fb291132e8b8458ad37c57289f13. Реализация 4471fc206096e939c1482ce0d27d875fcfc70d3f.

Изменены файлы docs/screens/api-1440.png,docs/screens/delay-1440.png,docs/screens/delay-390.png,docs/screens/empty-1440.png,docs/screens/empty-390.png,docs/screens/error-1440.png,docs/screens/error-390.png,docs/screens/loss-1440.png,docs/screens/loss-390.png,scripts/browser_check.py,src/signallab/baselines.py,tests/test_server.py,web/src/Sources.tsx,web/src/main.tsx.

В панели отсутствовали остатки по активам и сводные расходы, в потоке не показывались исполнения. Добавлены остатки брокера, включая перенос из предыдущих месяцев, накопленные комиссии, деньги, спрос и предложение, детализация исполнений. Устранено наложение периодических запросов. Проверка капитала по количествам и ценам каждого такта пассивной корзины.

В web выполнены npm ci --no-audit --no-fund и npm run build. python -m pytest -q — 100 успешно. python -m signallab.server и python scripts/browser_check.py — Chromium 1440 и 390 OK. Проверены выгрузка JSON, фильтр, клавиатура, повтор, стратегии, источники, движение, убыток, задержка, отсутствие данных, ошибка. Снимки в docs/screens. API потока без рыночных записей, исторический экран показывает покрытие. Реальные сделки не моделировались. После изменений требуется новый манифест T12 для doctor.

Следующему Codex — Сверить отрицательные контроли T12 и записать отдельный манифест. Не открывать защищённый период, не запускать T13. Сверить HEAD с origin/audit/T12-revision.
