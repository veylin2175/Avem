"""Ускорение за кристаллы: любой таймер (постройка, улучшение, поиск, изучение, погрузка,
производство) можно закончить сразу. Цена — SPEEDUP_CRYSTALS_PER_DAY за сутки оставшегося
времени, не меньше 1 кристалла. Не зависит от pygame."""
from __future__ import annotations

import math

from . import config


def crystals_for(seconds_left: float) -> int:
    """Сколько кристаллов стоит закончить таймер, которому осталось seconds_left секунд."""
    if seconds_left <= 0:
        return 0
    return max(1, math.ceil(seconds_left / 86400.0 * config.SPEEDUP_CRYSTALS_PER_DAY))
