"""Запускать при работающем локальном сервере, Playwright 1.62.0."""

import json
from pathlib import Path
from shutil import which

from playwright.sync_api import expect, sync_playwright

BASE = "http://127.0.0.1:8765"


def check(browser, width):
    p = browser.new_page(viewport={"width": width, "height": 1000}, reduced_motion="reduce")
    p.set_default_timeout(5000)
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.goto(BASE, wait_until="networkidle")
    expected = p.request.get(BASE + "/api/demo/trend/2026-06").json()
    equity = p.get_by_test_id("equity")
    number = float("".join(equity.inner_text().split()).replace(",", "."))
    assert number == round(float(expected["rows"][-1]["equity"]), 2)
    assert p.evaluate("document.body.scrollWidth") <= width
    assert p.locator(".buddy.active").count() == 0
    p.screenshot(path=f"docs/screens/api-{width}.png")
    with p.expect_download() as save:
        p.get_by_label("Скачать отчёт").click()
    assert json.loads(Path(save.value.path()).read_text()) == expected
    p.get_by_label("Актив").select_option("1")
    p.get_by_label("Фильтр").select_option("buy")
    assert p.locator("button.row .sell").count() == 0
    p.locator("button.row").first.focus()
    p.keyboard.press("Enter")
    dialog = p.locator("dialog[open]")
    expect(dialog).to_contain_text("Комиссия")
    expect(dialog).to_contain_text("Доступно")
    p.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    slider = p.get_by_label("Такт")
    slider.focus()
    p.keyboard.press("Home")
    expect(slider).to_have_value("1")
    p.get_by_text("Повтор", exact=True).click()
    expect(slider).not_to_have_value("1")
    p.get_by_text("Пауза", exact=True).first.click()
    p.get_by_label("Месяц").select_option("1")
    expect(p.locator(".capital .negative")).to_be_visible()
    p.get_by_label("Фильтр").select_option("all")
    with p.expect_response("**/api/demo/ridge/2026-01"):
        p.get_by_label("Стратегия").select_option("ridge")
    p.locator("button.row").first.click()
    expect(dialog).to_contain_text("ID снимка")
    p.keyboard.press("Escape")
    for mode in ("history", "paper"):
        p.get_by_label("Источник").select_option(mode)
        expect(p.get_by_role("status")).not_to_have_text("Загрузка…")
        expect(equity).to_have_count(0)
        assert p.evaluate("document.body.scrollWidth") <= width
    p.get_by_label("Источник").select_option("demo")
    expect(equity).to_be_visible()
    for name in ("hold", "cash", "passive"):
        with p.expect_response("**/api/demo/" + name + "/2026-01"):
            p.get_by_label("Стратегия").select_option(name)
        expect(p.get_by_text("Позиции и расходы")).to_be_visible()
    p.get_by_label("В начало").click()
    expect(slider).to_have_value("1")
    p.get_by_label("Настройки").click()
    p.get_by_label("Без движения").uncheck()
    p.get_by_label("Без движения").check()
    p.get_by_role("button", name="Закрыть").click()
    for state, selector in (("loss", ".capital .negative"), ("empty", ".notice"),
                            ("delay", ".warn"), ("error", ".notice")):
        p.get_by_label("Настройки").click()
        p.get_by_label("Сценарий").select_option(state)
        expect(p.locator(selector)).to_be_visible()
        if state == "delay":
            expect(equity).to_be_visible()
        if state != "loss":
            expect(p.get_by_label("Скачать отчёт")).to_be_disabled()
        assert p.evaluate("document.body.scrollWidth") <= width
        p.screenshot(path=f"docs/screens/{state}-{width}.png")
    p.get_by_text("Вернуться к расчёту").click()
    expect(equity).to_be_visible()
    assert not errors, errors
    p.close()
    print(width, "OK")


with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=which("chromium"))
    for width in (1440, 390):
        check(browser, width)
    browser.close()
