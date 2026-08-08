"""Чтение конфигурации из переменных окружения / файла .env.

Реальные переменные окружения имеют приоритет над значениями из .env —
.env только подставляет значения по умолчанию для того, что не задано.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

DEFAULT_URL = "https://www.webasyst.ru/store/developers/"
DEFAULT_DB_PORT = 5432
DEFAULT_TIMEOUT = 30
# Ниже этого числа распарсенных записей считаем, что страница отдала
# не тот контент (антибот-заглушка, смена вёрстки и т.п.), и не пишем снимок.
DEFAULT_MIN_DEVELOPERS = 50


class ConfigError(RuntimeError):
    """Не удалось собрать корректную конфигурацию из окружения."""


@dataclass(frozen=True)
class Config:
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    url: str
    timeout: int
    min_developers: int


def load_config(env_file: str | Path | None = None) -> Config:
    """Загружает конфигурацию из окружения / .env.

    По умолчанию ищет .env рядом со скриптом (текущая рабочая директория
    процесса), как это принято для python-dotenv.
    """
    load_dotenv(dotenv_path=env_file, override=False)

    db_host = os.environ.get("WATOP_DB_HOST")
    db_name = os.environ.get("WATOP_DB_DATABASE")
    db_user = os.environ.get("WATOP_DB_USER")
    db_password = os.environ.get("WATOP_DB_PASSWORD")

    missing = [
        name
        for name, value in (
            ("WATOP_DB_HOST", db_host),
            ("WATOP_DB_DATABASE", db_name),
            ("WATOP_DB_USER", db_user),
            ("WATOP_DB_PASSWORD", db_password),
        )
        if not value
    ]
    if missing:
        raise ConfigError(
            "Не заданы обязательные переменные окружения: " + ", ".join(missing)
        )

    port_raw = os.environ.get("WATOP_DB_PORT")
    try:
        db_port = int(port_raw) if port_raw else DEFAULT_DB_PORT
    except ValueError as exc:
        raise ConfigError(f"WATOP_DB_PORT должен быть числом, получено: {port_raw!r}") from exc

    timeout_raw = os.environ.get("WATOP_TIMEOUT")
    try:
        timeout = int(timeout_raw) if timeout_raw else DEFAULT_TIMEOUT
    except ValueError as exc:
        raise ConfigError(f"WATOP_TIMEOUT должен быть числом, получено: {timeout_raw!r}") from exc

    min_dev_raw = os.environ.get("WATOP_MIN_DEVELOPERS")
    try:
        min_developers = int(min_dev_raw) if min_dev_raw else DEFAULT_MIN_DEVELOPERS
    except ValueError as exc:
        raise ConfigError(
            f"WATOP_MIN_DEVELOPERS должен быть числом, получено: {min_dev_raw!r}"
        ) from exc

    return Config(
        db_host=db_host,
        db_port=db_port,
        db_name=db_name,
        db_user=db_user,
        db_password=db_password,
        url=os.environ.get("WATOP_URL", DEFAULT_URL),
        timeout=timeout,
        min_developers=min_developers,
    )
