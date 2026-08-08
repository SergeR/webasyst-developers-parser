"""Загрузка HTML страницы топа разработчиков."""

from __future__ import annotations

import logging
import time

import requests

logger = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) watop-parser/1.0 "
    "(+https://github.com/; cron job collecting public rating data)"
)

MAX_RETRIES = 2
RETRY_BACKOFF_SECONDS = 3


class FetchError(Exception):
    """Не удалось получить страницу. Атрибут http_status может быть None (сетевая ошибка)."""

    def __init__(self, message: str, http_status: int | None = None):
        super().__init__(message)
        self.http_status = http_status


def fetch_html(url: str, timeout: int) -> str:
    """Скачивает страницу и возвращает её HTML как текст (UTF-8).

    Повторяет запрос при сетевых ошибках и 5xx-ответах (до MAX_RETRIES раз
    с линейным backoff). При не-2xx ответе или исчерпании попыток бросает
    FetchError с заполненным http_status, если он известен.
    """
    last_error: Exception | None = None
    last_status: int | None = None

    for attempt in range(MAX_RETRIES + 1):
        try:
            response = requests.get(
                url,
                headers={"User-Agent": USER_AGENT},
                timeout=timeout,
            )
        except requests.RequestException as exc:
            last_error = exc
            logger.warning("Попытка %s: ошибка сети при запросе %s: %s", attempt + 1, url, exc)
        else:
            last_status = response.status_code
            if response.status_code == 200:
                response.encoding = "utf-8"
                return response.text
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
        raise FetchError(f"HTTP {last_status} при запросе {url} после повторов", http_status=last_status)
    raise FetchError(f"Сетевая ошибка при запросе {url}: {last_error}")
