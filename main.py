"""Точка входа: python main.py [--seed N] [--windowed] [--size 1600x900] [--new]"""
import argparse

from game import config
from game.app import App


def parse_size(text: str) -> tuple:
    w, h = text.lower().split("x")
    return int(w), int(h)


def main() -> None:
    parser = argparse.ArgumentParser(description="Космический симулятор: карта звёздной системы")
    parser.add_argument("--seed", type=int, default=None, help="зерно генерации (одинаковое зерно — одинаковая система)")
    parser.add_argument("--windowed", action="store_true", help="запустить в окне, а не на весь экран")
    parser.add_argument("--size", type=parse_size, default=None, help="размер окна, например 1600x900 (включает оконный режим)")
    parser.add_argument("--new", action="store_true", help="новая игра: не загружать сохранение (оно будет перезаписано)")
    args = parser.parse_args()

    fullscreen = config.FULLSCREEN and not args.windowed and args.size is None
    App(seed=args.seed, size=args.size or config.WINDOW_SIZE, fullscreen=fullscreen,
        load_save=not args.new).run()


if __name__ == "__main__":
    main()
