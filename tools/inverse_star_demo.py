"""Инверсивная звезда — теперь в основной игре (клавиша N, сканер в секторе сканеров).

Этот файл просто запускает игру сразу у инверсивной звезды. Код — game/inverse.py (склейка
сторон, нора, волна), game/starsystem.py (generate_inverse_system), настройки — config.INVERSE.

Управление: Пробел или клик по норе — на другую сторону; остальное как в игре.

Запуск (из папки проекта):
    py tools\\inverse_star_demo.py
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def main() -> None:
    from game.app import App
    app = App()
    app.go_to("inverse", instant=True)
    app.run()


if __name__ == "__main__":
    main()
