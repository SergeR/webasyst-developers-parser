from decimal import Decimal
from pathlib import Path

import pytest

from watop.parser import ParsingError, parse_developers

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "developers_sample.html"


@pytest.fixture
def sample_html() -> str:
    return FIXTURE_PATH.read_text(encoding="utf-8")


def test_parses_all_rows(sample_html):
    result = parse_developers(sample_html)
    assert len(result.rows) == 8
    assert result.item_errors == []


def test_ids_and_ranks_extracted(sample_html):
    result = parse_developers(sample_html)
    by_id = {row.developer_id: row for row in result.rows}

    assert by_id[934303].rank == 1
    assert by_id[934303].name == "Bodysite"
    assert by_id[1003320].name == "Easyweb"
    assert by_id[764301].rank == 274


def test_missing_rate_attrs_default_to_zero(sample_html):
    """Welldi (id=667213) имеет класс is-widget-developer, но НЕ имеет
    data-widget-rate — атрибут должен трактоваться как 0, а не как ошибка.
    """
    result = parse_developers(sample_html)
    welldi = next(row for row in result.rows if row.developer_id == 667213)
    assert welldi.widget_rate == Decimal(0)
    assert welldi.rate == Decimal("3416.9570783333")


def test_tail_entries_without_any_rate_attrs(sample_html):
    """Записи в хвосте топа (rank 274-276) вообще не имеют data-*-rate —
    все рейтинги должны быть 0, но rank/id/name разобраны корректно.
    """
    result = parse_developers(sample_html)
    tail = [row for row in result.rows if row.rank >= 274]
    assert len(tail) == 3
    for row in tail:
        assert row.rate == Decimal(0)
        assert row.app_rate == Decimal(0)
        assert row.theme_rate == Decimal(0)
        assert row.plugin_rate == Decimal(0)
        assert row.widget_rate == Decimal(0)

    pashok = next(row for row in tail if row.developer_id == 764301)
    assert pashok.name == "Pashok"


def test_rate_equals_sum_of_parts_no_warnings(sample_html):
    """На выбранных фикстурных записях сумма частей сходится с data-rate в
    пределах допустимой погрешности округления сайта (см.
    RATE_SUM_TOLERANCE), поэтому invariant_warnings должен быть пуст.
    """
    result = parse_developers(sample_html)
    assert result.invariant_warnings == []
    for row in result.rows:
        parts_sum = row.app_rate + row.theme_rate + row.plugin_rate + row.widget_rate
        assert abs(row.rate - parts_sum) <= Decimal("0.000001")


def test_second_ul_occurrence_in_script_is_ignored(sample_html):
    """Фикстура содержит второе текстовое упоминание s-developers-list внутри
    <script>, как на реальной странице — парсер не должен на него реагировать
    и должен вернуть ровно записи из настоящего <ul>.
    """
    result = parse_developers(sample_html)
    assert len(result.rows) == 8


def test_missing_list_raises_parsing_error():
    with pytest.raises(ParsingError):
        parse_developers("<html><body><p>страница сломана</p></body></html>")


def test_empty_list_raises_parsing_error():
    with pytest.raises(ParsingError):
        parse_developers('<html><body><ul class="s-developers-list"></ul></body></html>')


def test_broken_item_is_skipped_not_fatal():
    html = """
    <ul class="s-developers-list">
        <li class="s-developer" data-rate="10">
            <a href="/store/developer/111/">NoCountSpanAtAll</a>
        </li>
        <li class="s-developer" data-rate="5">
            <span class="count">2</span>
            <a href="/store/developer/222/">GoodOne</a>
        </li>
    </ul>
    """
    result = parse_developers(html)
    assert len(result.rows) == 1
    assert result.rows[0].developer_id == 222
    assert len(result.item_errors) == 1
