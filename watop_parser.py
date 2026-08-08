#!/usr/bin/env python3
"""Точка входа: забирает страницу топа разработчиков Webasyst,
парсит рейтинги и пишет снимок в PostgreSQL. Предназначен для запуска по cron.

Использование:
    python watop_parser.py            # обычный прогон, пишет в БД
    python watop_parser.py --dry-run  # только скачать и распарсить, в БД не писать
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import os
import sys

from watop import db
from watop.config import ConfigError, load_config
from watop.fetcher import FetchError, fetch_html
from watop.parser import ParsingError, parse_developers

logger = logging.getLogger("watop_parser")


def setup_logging() -> None:
    level_name = os.environ.get("WATOP_LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def print_dry_run_summary(rows) -> None:
    print(f"Всего распарсено записей: {len(rows)}")
    print("Первые 5:")
    for row in rows[:5]:
        print(f"  #{row.rank} id={row.developer_id} {row.name!r} rate={row.rate}")
    print("Последние 5:")
    for row in rows[-5:]:
        print(f"  #{row.rank} id={row.developer_id} {row.name!r} rate={row.rate}")


def run(dry_run: bool) -> int:
    try:
        config = load_config()
    except ConfigError as exc:
        logger.error("Ошибка конфигурации: %s", exc)
        return 2

    if dry_run:
        # Dry-run не трогает БД вообще — ни runs, ни parse_errors.
        try:
            html = fetch_html(config.url, config.timeout)
        except FetchError as exc:
            logger.error("Ошибка загрузки страницы: %s", exc)
            return 1
        try:
            result = parse_developers(html)
        except ParsingError as exc:
            logger.error("Ошибка парсинга: %s", exc)
            return 1
        for warning in result.item_errors:
            logger.warning("Не удалось разобрать запись: %s", warning)
        for warning in result.invariant_warnings:
            logger.warning("Расхождение суммы рейтингов: %s", warning)
        print_dry_run_summary(result.rows)
        return 0

    conn = db.connect(config)
    run_id = db.start_run(conn)
    logger.info("Начат прогон run_id=%s", run_id)

    try:
        html = fetch_html(config.url, config.timeout)
    except FetchError as exc:
        logger.error("Ошибка загрузки страницы: %s", exc)
        db.log_error(config, run_id, "http", str(exc), http_status=exc.http_status, url=config.url)
        db.finish_run(conn, run_id, "failed", http_status=exc.http_status, developers_found=0)
        return 1

    try:
        result = parse_developers(html)
    except ParsingError as exc:
        logger.error("Ошибка парсинга: %s", exc)
        db.log_error(config, run_id, "parsing", str(exc), http_status=200, url=config.url)
        db.finish_run(conn, run_id, "failed", http_status=200, developers_found=0)
        return 1

    if len(result.rows) < config.min_developers:
        message = (
            f"Распарсено только {len(result.rows)} записей, "
            f"меньше порога {config.min_developers} — снимок не сохранён "
            "(похоже на антибот-заглушку или смену вёрстки страницы)"
        )
        logger.error(message)
        db.log_error(config, run_id, "parsing", message, http_status=200, url=config.url)
        db.finish_run(conn, run_id, "failed", http_status=200, developers_found=len(result.rows))
        return 1

    for warning in result.item_errors:
        logger.warning("Не удалось разобрать запись: %s", warning)
        db.log_error(config, run_id, "parsing", warning, http_status=200, url=config.url)

    for warning in result.invariant_warnings:
        logger.warning("Расхождение суммы рейтингов: %s", warning)
        db.log_error(config, run_id, "parsing", warning, http_status=200, url=config.url)

    checked_at = dt.datetime.now(dt.timezone.utc)
    try:
        db.save_snapshot(conn, run_id, result.rows, checked_at)
    except Exception as exc:  # noqa: BLE001 - хотим залогировать и завершить прогон при любой ошибке БД
        logger.exception("Ошибка записи снимка в БД")
        db.log_error(config, run_id, "db", str(exc), url=config.url)
        db.finish_run(conn, run_id, "failed", http_status=200, developers_found=len(result.rows))
        return 1

    db.finish_run(conn, run_id, "ok", http_status=200, developers_found=len(result.rows))
    logger.info("Прогон run_id=%s завершён успешно, записей: %s", run_id, len(result.rows))
    return 0


def main() -> None:
    setup_logging()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="только скачать и распарсить страницу, ничего не писать в БД",
    )
    args = parser.parse_args()
    sys.exit(run(dry_run=args.dry_run))


if __name__ == "__main__":
    main()
