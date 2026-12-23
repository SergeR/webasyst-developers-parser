"""Тесты обхода антибот-заглушки webasyst.ru в watop.fetcher.fetch_html.

Заглушка — 200 OK на ~1 КБ: скрипт пишет cookie access_token (значение
приходит от сервера в открытом виде) и перезагружает страницу. fetch_html
должен повторить это без браузера: извлечь токен из заглушки и сделать
повторный запрос с cookie.
"""

from pathlib import Path
from unittest import mock

import pytest

from watop.fetcher import FetchError, fetch_html

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "antibot_stub.html"
URL = "https://www.webasyst.ru/store/developers/"
STUB_TOKEN = "108233925:0123456789abcdef0123456789abcdef"
REAL_HTML = '<html><body><h1>Разработчики Webasyst</h1></body></html>'


class FakeResponse:
    """Минимальный аналог requests.Response для нужд fetch_html."""

    def __init__(self, text: str, status_code: int = 200):
        self.text = text
        self.status_code = status_code
        self.encoding = None


class _CookieJar:
    """Записывает вызовы set(), чтобы тесты могли проверить, какую cookie поставил fetch_html."""

    def __init__(self):
        self.set_calls: list[tuple[str, str, str]] = []

    def set(self, name: str, value: str, path: str) -> None:
        self.set_calls.append((name, value, path))


def _make_session(get_responses):
    """mock.Session: get() по очереди возвращает ответы из get_responses."""
    session = mock.Mock()
    session.get = mock.Mock(side_effect=get_responses)
    session.cookies = _CookieJar()
    return session


@pytest.fixture
def stub_html() -> str:
    return FIXTURE_PATH.read_text(encoding="utf-8")


def test_stub_is_detected_and_token_extracted(stub_html):
    """Токен извлекается из реального тела заглушки (фикстура = живой ответ 2026-12-23)."""
    from watop.fetcher import ACCESS_TOKEN_RE

    match = ACCESS_TOKEN_RE.search(stub_html)
    assert match is not None
    assert match.group(1).strip() == STUB_TOKEN


def test_fetch_replays_stub_with_cookie(stub_html):
    """Заглушка → cookie access_token → повторный запрос возвращает настоящий HTML."""
    session = _make_session([FakeResponse(stub_html), FakeResponse(REAL_HTML)])

    with mock.patch("watop.fetcher.requests.Session", mock.Mock(return_value=session)):
        result = fetch_html(URL, timeout=10)

    assert result == REAL_HTML
    assert session.get.call_count == 2
    session.get.assert_called_with(URL, timeout=10)
    # fetch_html должен был установить cookie с тем самым токеном из заглушки.
    assert session.cookies.set_calls == [("access_token", STUB_TOKEN, "/")]


def test_real_page_returned_without_retries():
    """Без заглушки страница возвращается с первого запроса, cookie не трогается."""
    session = _make_session([FakeResponse(REAL_HTML)])

    with mock.patch("watop.fetcher.requests.Session", mock.Mock(return_value=session)):
        result = fetch_html(URL, timeout=10)

    assert result == REAL_HTML
    assert session.get.call_count == 1
    assert session.cookies.set_calls == []


def test_stub_loop_raises_fetch_error(stub_html):
    """Если сервер продолжает отдавать заглушку даже с cookie — FetchError(200), не вечный цикл."""
    # Заглушка на каждый запрос, включая запросы с cookie.
    responses = [FakeResponse(stub_html) for _ in range(3)]
    session = _make_session(responses)

    with mock.patch("watop.fetcher.requests.Session", mock.Mock(return_value=session)):
        with pytest.raises(FetchError) as exc_info:
            fetch_html(URL, timeout=10)

    assert exc_info.value.http_status == 200
    # Ровно MAX_TOKEN_ATTEMPTS + 1 запросов — по числу попыток пройти заглушку.
    assert session.get.call_count == 3


def test_http_500_is_retried(monkeypatch):
    """5xx по-прежнему ретраится: два 500, затем 200 с настоящей страницей."""
    session = _make_session(
        [
            FakeResponse("oops", status_code=500),
            FakeResponse("oops", status_code=500),
            FakeResponse(REAL_HTML),
        ]
    )
    monkeypatch.setattr("time.sleep", lambda *_: None)

    with mock.patch("watop.fetcher.requests.Session", mock.Mock(return_value=session)):
        result = fetch_html(URL, timeout=10)

    assert result == REAL_HTML
    assert session.get.call_count == 3
