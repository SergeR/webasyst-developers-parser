-- Схема БД для парсера Webasyst Developers Top.
-- PostgreSQL 17 (должна работать и на более старых 1x версиях).
-- Скрипт идемпотентен: можно запускать повторно на уже созданной БД.

-- Один прогон парсера. Позволяет отличить "разработчика не было в топе"
-- от "парсер в этот раз не отработал".
CREATE TABLE IF NOT EXISTS runs (
    id                bigserial PRIMARY KEY,
    started_at        timestamptz NOT NULL DEFAULT now(),
    finished_at       timestamptz,
    status            text NOT NULL DEFAULT 'running'
                          CHECK (status IN ('running', 'ok', 'failed')),
    http_status       int,
    developers_found  int
);

-- Текущее состояние справочника разработчиков.
CREATE TABLE IF NOT EXISTS developers (
    id             bigint PRIMARY KEY,   -- ID разработчика с сайта Webasyst
    name           text NOT NULL,
    first_seen_at  timestamptz NOT NULL,
    last_seen_at   timestamptz NOT NULL
);

-- История изменений названия разработчика.
-- Первая запись (old_name IS NULL) создаётся при первом появлении разработчика,
-- далее — при каждой фактической смене имени.
CREATE TABLE IF NOT EXISTS developer_name_history (
    id            bigserial PRIMARY KEY,
    developer_id  bigint NOT NULL REFERENCES developers(id),
    old_name      text,
    new_name      text NOT NULL,
    changed_at    timestamptz NOT NULL,
    run_id        bigint REFERENCES runs(id)
);

CREATE INDEX IF NOT EXISTS idx_dev_name_history_dev_time
    ON developer_name_history (developer_id, changed_at DESC);

-- Временной ряд рейтингов — по одной строке на разработчика на прогон.
-- Отсутствующий на странице data-*-rate атрибут означает 0, а не "неизвестно"
-- (проверено на живых данных: сумма частей всегда сходится с data-rate).
CREATE TABLE IF NOT EXISTS developer_ratings (
    id            bigserial PRIMARY KEY,
    developer_id  bigint NOT NULL REFERENCES developers(id),
    run_id        bigint NOT NULL REFERENCES runs(id),
    checked_at    timestamptz NOT NULL,
    rank          int NOT NULL,                          -- span.count на странице
    rate          numeric(20, 10) NOT NULL DEFAULT 0,
    app_rate      numeric(20, 10) NOT NULL DEFAULT 0,
    theme_rate    numeric(20, 10) NOT NULL DEFAULT 0,
    plugin_rate   numeric(20, 10) NOT NULL DEFAULT 0,
    widget_rate   numeric(20, 10) NOT NULL DEFAULT 0,
    UNIQUE (run_id, developer_id)
);

CREATE INDEX IF NOT EXISTS idx_dev_ratings_dev_time
    ON developer_ratings (developer_id, checked_at DESC);
CREATE INDEX IF NOT EXISTS idx_dev_ratings_run
    ON developer_ratings (run_id);

-- Лог ошибок запроса/парсинга — пригодится для анализа, если страница
-- сменит URL или формат.
CREATE TABLE IF NOT EXISTS parse_errors (
    id            bigserial PRIMARY KEY,
    run_id        bigint REFERENCES runs(id),
    occurred_at   timestamptz NOT NULL DEFAULT now(),
    error_type    text NOT NULL
                      CHECK (error_type IN ('http', 'parsing', 'db', 'config')),
    http_status   int,
    message       text NOT NULL,
    url           text
);

CREATE INDEX IF NOT EXISTS idx_parse_errors_run
    ON parse_errors (run_id);
