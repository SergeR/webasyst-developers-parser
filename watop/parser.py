"""Разбор HTML страницы https://www.webasyst.ru/store/developers/.

Ожидаемая структура (проверено на живой странице 2026-08-08):

    <ul class="s-developers-list">
      <li class="s-developer ..." data-rate="3706.9688233333"
          data-app-rate="..." data-theme-rate="..." data-plugin-rate="..."
          data-widget-rate="...">
        ...
        <span class="count">2</span>
        ...
        <a href="/store/developer/1003320/">Easyweb</a>
        ...
      </li>
      ...
    </ul>

Не все data-*-rate атрибуты присутствуют у каждой записи — отсутствующий
атрибут означает 0, а не "неизвестно" (сумма частей всегда сходится с
data-rate на живых данных, включая случаи, когда классы is-*-developer
есть, а соответствующего data-*-rate атрибута нет).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from bs4 import BeautifulSoup

from watop.models import DeveloperRow

DEVELOPER_ID_RE = re.compile(r"/store/developer/(\d+)/")

# Ниже этого расхождения между data-rate и суммой частей считаем "в пределах
# погрешности округления на стороне сайта" (на практике расхождения там
# порядка 1e-9) и не сообщаем как аномалию.
RATE_SUM_TOLERANCE = Decimal("0.000001")


class ParsingError(Exception):
    """Страница не содержит ожидаемой структуры (список разработчиков не найден)."""


@dataclass
class ParseResult:
    rows: list[DeveloperRow] = field(default_factory=list)
    # Записи <li>, которые не удалось разобрать (нет ссылки/id и т.п.) — не фатально,
    # остальные записи всё равно обрабатываются.
    item_errors: list[str] = field(default_factory=list)
    # Случаи, когда data-rate не равен сумме data-app/theme/plugin/widget-rate
    # сверх допустимой погрешности — сигнал, что на странице появился новый
    # вид рейтинга или формат изменился. Не фатально.
    invariant_warnings: list[str] = field(default_factory=list)


def _decimal_attr(li, attr: str) -> Decimal:
    raw = li.get(attr)
    if raw is None:
        return Decimal(0)
    try:
        return Decimal(raw)
    except InvalidOperation:
        raise ValueError(f"атрибут {attr}={raw!r} не является числом")


def parse_developers(html: str) -> ParseResult:
    """Разбирает HTML страницы топа разработчиков.

    Бросает ParsingError, если список разработчиков вообще не найден
    (антибот-заглушка, смена вёрстки, редизайн страницы и т.п.) — вызывающий
    код должен трактовать это как повод не писать снимок в БД.
    """
    soup = BeautifulSoup(html, "lxml")
    ul = soup.find("ul", class_="s-developers-list")
    if ul is None:
        raise ParsingError('На странице не найден <ul class="s-developers-list">')

    items = ul.find_all("li", class_="s-developer", recursive=False)
    if not items:
        raise ParsingError('<ul class="s-developers-list"> найден, но не содержит <li class="s-developer">')

    result = ParseResult()

    for index, li in enumerate(items):
        try:
            count_span = li.find("span", class_="count")
            if count_span is None or not count_span.get_text(strip=True).isdigit():
                raise ValueError("не найден или нечисловой <span class='count'>")
            rank = int(count_span.get_text(strip=True))

            link = li.find("a", href=DEVELOPER_ID_RE)
            if link is None:
                raise ValueError("не найдена ссылка вида /store/developer/<id>/")
            match = DEVELOPER_ID_RE.search(link["href"])
            developer_id = int(match.group(1))
            name = link.get_text(strip=True)
            if not name:
                raise ValueError("пустое имя разработчика")

            rate = _decimal_attr(li, "data-rate")
            app_rate = _decimal_attr(li, "data-app-rate")
            theme_rate = _decimal_attr(li, "data-theme-rate")
            plugin_rate = _decimal_attr(li, "data-plugin-rate")
            widget_rate = _decimal_attr(li, "data-widget-rate")
        except ValueError as exc:
            result.item_errors.append(f"запись #{index}: {exc}")
            continue

        parts_sum = app_rate + theme_rate + plugin_rate + widget_rate
        if abs(rate - parts_sum) > RATE_SUM_TOLERANCE:
            result.invariant_warnings.append(
                f"developer_id={developer_id}: data-rate={rate} != сумма частей={parts_sum}"
            )

        result.rows.append(
            DeveloperRow(
                developer_id=developer_id,
                name=name,
                rank=rank,
                rate=rate,
                app_rate=app_rate,
                theme_rate=theme_rate,
                plugin_rate=plugin_rate,
                widget_rate=widget_rate,
            )
        )

    return result
