"""Загрузка HTML страницы топа разработчиков."""

from __future__ import annotations

import logging
import re
import time

import requests

logger = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) watop-parser/1.0 "
    "(+https://github.com/; cron job collecting public rating data)"
)

MAX_RETRIES = 2
RETRY_BACKOFF_SECONDS = 3

# Антибот-заглушка webasyst.ru: сервер отвечает 200 OK на ~1 КБ HTML, в котором
# скрипт делает document.cookie = "access_token=<значение>;path=/;max-age=600"
# и перезагружает страницу. Значение токена приходит от сервера в открытом
# виде — JS ничего не вычисляет, поэтому достаточно вытащить его из заглушки
# и повторить запрос с этой cookie (браузер не нужен).
ACCESS_TOKEN_RE = re.compile(
    r'document\.cookie\s*=\s*["\']access_token=([^;"\']+)\s*;'
)
# Сколько раз пытаться пройти заглушку (защита от вечного цикла, если сайт
# начнёт отдавать токен, но страницу всё равно не отдаст).
MAX_TOKEN_ATTEMPTS = 2


class FetchError(Exception):
    """Не удалось получить страницу. Атрибут http_status может быть None (сетевая ошибка)."""

    def __init__(self, message: str, http_status: int | None = None):
        super().__init__(message)
        self.http_status = http_status


def _get_with_retries(session: requests.Session, url: str, timeout: int) -> requests.Response:
    """Одна попытка загрузки с повторами при сетевых ошибках и 5xx.

    Бросает FetchError при не-2xx или исчерпании попыток.
    """
    last_error: Exception | None = None
    last_status: int | None = None

    for attempt in range(MAX_RETRIES + 1):
        try:
            response = session.get(url, timeout=timeout)
        except requests.RequestException as exc:
            last_error = exc
            logger.warning("Попытка %s: ошибка сети при запросе %s: %s", attempt + 1, url, exc)
        else:
            last_status = response.status_code
            if response.status_code == 200:
                response.encoding = "utf-8"
                return response
            if response.status_code < 500:
                # 4xx — повторять бессмысленно, страница/URL так и останется недоступной.
                raise FetchError(
                    f"HTTP {response.status_code} при запросе {url}",
                    http_status=response.status_code,
                )
            logger.warning(
                "Попытка %s: HTTP %s при запросе %s", attempt + 1, response.status_code, url
            )

        if attempt < MAX_RETRIES:
            time.sleep(RETRY_BACKOFF_SECONDS * (attempt + 1))

    if last_status is not None:
        raise FetchError(
            f"HTTP {last_status} при запросе {url} после повторов", http_status=last_status
        )
    raise FetchError(f"Сетевая ошибка при запросе {url}: {last_error}")


def fetch_html(url: str, timeout: int) -> str:
    """Скачивает страницу и возвращает её HTML как текст (UTF-8).

    Использует requests.Session: если сервер ответил 200 OK антибот-заглушкой
    со скриптом document.cookie = "access_token=...;max-age=600", извлекает
    токен из тела заглушки и повторяет запрос с cookie access_token —
    ровно то, что сделал бы браузер, выполнив этот скрипт.
    """
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    for token_attempt in range(MAX_TOKEN_ATTEMPTS + 1):
        response = _get_with_retries(session, url, timeout)
        match = ACCESS_TOKEN_RE.search(response.text)
        if match is None:
            # Заглушки нет — это настоящий HTML (или уже не заглушка).
            return response.text

        token = match.group(1).strip()
        logger.info(
            "Попытка %s: получена антибот-заглушка, повторяю запрос с cookie access_token",
            token_attempt + 1,
        )
        # Повтор запроса с этой cookie и есть то, что делает window.location.reload().
        session.cookies.set("access_token", token, path="/")
        time.sleep(1)  # короткая пауза, чтобы не долбить сервер мгновенными перезагрузками

    raise FetchError(
        f"Сервер {url} продолжает отдавать антибот-заглушку после {MAX_TOKEN_ATTEMPTS + 1} "
        f"попыток пройти её с cookie access_token",
        http_status=200,
    )
