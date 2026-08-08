"""Структуры данных, которыми обмениваются модули парсера."""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class DeveloperRow:
    """Одна запись разработчика, полученная со страницы топа."""

    developer_id: int
    name: str
    rank: int
    rate: Decimal
    app_rate: Decimal
    theme_rate: Decimal
    plugin_rate: Decimal
    widget_rate: Decimal
