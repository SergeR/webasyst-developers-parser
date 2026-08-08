"""Слой работы с PostgreSQL: старт/финиш прогона, запись снимка рейтингов,
лог ошибок.
"""

from __future__ import annotations

import datetime as dt
import logging

import psycopg

from watop.config import Config
from watop.models import DeveloperRow

logger = logging.getLogger(__name__)


def connect(config: Config) -> psycopg.Connection:
    return psycopg.connect(
        host=config.db_host,
        port=config.db_port,
        dbname=config.db_name,
        user=config.db_user,
        password=config.db_password,
    )


def start_run(conn: psycopg.Connection) -> int:
    """Создаёт строку в runs со статусом 'running' и сразу коммитит её —
    чтобы run_id существовал независимо от исхода остального прогона и его
    можно было использовать для записи ошибок даже при падении дальше.
    """
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO runs (started_at, status) VALUES (now(), 'running') RETURNING id"
        )
        run_id = cur.fetchone()[0]
    conn.commit()
    return run_id


def finish_run(
    conn: psycopg.Connection,
    run_id: int,
    status: str,
    http_status: int | None = None,
    developers_found: int | None = None,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE runs
            SET finished_at = now(), status = %s, http_status = %s, developers_found = %s
            WHERE id = %s
            """,
            (status, http_status, developers_found, run_id),
        )
    conn.commit()


def log_error(
    config: Config,
    run_id: int | None,
    error_type: str,
    message: str,
    http_status: int | None = None,
    url: str | None = None,
) -> None:
    """Пишет строку в parse_errors через отдельное короткое соединение, чтобы
    ошибка сохранилась, даже если основная транзакция снимка была отменена.
    """
    try:
        with connect(config) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO parse_errors (run_id, error_type, http_status, message, url)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (run_id, error_type, http_status, message, url),
                )
            conn.commit()
    except psycopg.Error:
        # Логирование ошибки не должно само по себе валить процесс —
        # оригинальная ошибка уже выведена в лог вызывающим кодом.
        logger.exception("Не удалось записать ошибку в parse_errors")


def save_snapshot(
    conn: psycopg.Connection,
    run_id: int,
    rows: list[DeveloperRow],
    checked_at: dt.datetime,
) -> None:
    """Записывает снимок рейтингов одной транзакцией: апдейт справочника
    developers, история переименований, строки рейтингов.
    """
    if not rows:
        return

    ids = [row.developer_id for row in rows]

    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute("SELECT id, name FROM developers WHERE id = ANY(%s)", (ids,))
            existing_names = dict(cur.fetchall())

            history_entries: list[tuple[int, str | None, str, dt.datetime, int]] = []

            for row in rows:
                old_name = existing_names.get(row.developer_id)
                if old_name is None:
                    cur.execute(
                        """
                        INSERT INTO developers (id, name, first_seen_at, last_seen_at)
                        VALUES (%s, %s, %s, %s)
                        """,
                        (row.developer_id, row.name, checked_at, checked_at),
                    )
                    history_entries.append((row.developer_id, None, row.name, checked_at, run_id))
                else:
                    cur.execute(
                        "UPDATE developers SET name = %s, last_seen_at = %s WHERE id = %s",
                        (row.name, checked_at, row.developer_id),
                    )
                    if old_name != row.name:
                        history_entries.append(
                            (row.developer_id, old_name, row.name, checked_at, run_id)
                        )

            if history_entries:
                cur.executemany(
                    """
                    INSERT INTO developer_name_history
                        (developer_id, old_name, new_name, changed_at, run_id)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    history_entries,
                )

            cur.executemany(
                """
                INSERT INTO developer_ratings
                    (developer_id, run_id, checked_at, rank, rate,
                     app_rate, theme_rate, plugin_rate, widget_rate)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                [
                    (
                        row.developer_id,
                        run_id,
                        checked_at,
                        row.rank,
                        row.rate,
                        row.app_rate,
                        row.theme_rate,
                        row.plugin_rate,
                        row.widget_rate,
                    )
                    for row in rows
                ],
            )
