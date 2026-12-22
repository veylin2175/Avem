"""Сохранение игры в JSON.

Что хранится (формат версии 2):
{
  "version": 2,
  "saved_at": "2026-10-27T22:10:00",
  "player":   {"nickname": "Adem", "xp": 0, "scores": {...}, "currencies": {...}},
  "world":    {"seed": 123456,                 # из него генерируются ВСЕ системы
               "current": "home",              # в какой системе игрок сейчас
               "explored": {"home": [[q, r], ...], "blue": [...], ...},   # открытые сектора
               "fleet": {"next_id": 3, "selected": null,                  # корабли
                         "ships": [{"id": 1, "type": "battleship", "system": "home",
                                    "at": "planet:3",       # на орбите чего (null — в полёте)
                                    "state": "orbit",       # orbit / pending (отсчёт) / flying
                                    "target": null, "countdown": 0, "dest": null,
                                    "x": ..., "y": ..., "angle": 30}, ...]}},
  "settings": {"skin": "nebula", "show_grid": true}
}

Сохранения версии 1 (без кораблей) подхватываются частично: игрок и настройки сохраняются,
карта открытых секторов и флот создаются заново.

Системы целиком (планеты, астероиды, позиции и т.п.) не хранятся: они однозначно получаются из seed.
Хранится только то, что меняется по ходу игры.

Запись атомарная: сначала во временный файл, потом замена — при сбое старое сохранение
не портится. Повреждённый файл переименовывается в *.broken, игра начинается заново.
"""
from __future__ import annotations

import json
import os
import time

from . import config

VERSION = 2


def default_path() -> str:
    return config.SAVE_PATH


def load(path: str | None = None) -> dict | None:
    """Читает сохранение. None — если файла нет или он повреждён."""
    path = path or default_path()
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or "world" not in data:
            raise ValueError("неизвестный формат")
        return data
    except (OSError, ValueError) as e:
        broken = path + ".broken"
        try:
            os.replace(path, broken)
        except OSError:
            pass
        print(f"[save] Сохранение повреждено ({e}), начинаю новую игру. Старый файл: {broken}")
        return None


def save(data: dict, path: str | None = None) -> None:
    path = path or default_path()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    data = dict(data, version=VERSION, saved_at=time.strftime("%Y-%m-%dT%H:%M:%S"))
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


# --- мир ⇄ словарь ---------------------------------------------------------------------
def explored_to_dict(systems: dict) -> dict:
    return {name: sorted([h.q, h.r] for h, s in sys_.sectors.items() if s.explored)
            for name, sys_ in systems.items()}


def apply_explored(systems: dict, explored: dict) -> None:
    """Восстанавливает открытые сектора из сохранения (системы без записи не трогаем)."""
    for name, cells in (explored or {}).items():
        sys_ = systems.get(name)
        if sys_ is None:
            continue
        opened = {tuple(c) for c in cells}
        for h, sector in sys_.sectors.items():
            sector.explored = (h.q, h.r) in opened
