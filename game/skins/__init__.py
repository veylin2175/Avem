"""Скины — разные варианты внешнего вида системы. Выбор — config.DEFAULT_SKIN.

Чтобы добавить скин: создайте модуль рядом (см. base.py) и допишите класс в SKINS.
"""
from .base import Skin

SKINS: list = []
try:                                   # нужен numpy; без него скин просто недоступен
    from .nebula import NebulaSkin
    SKINS.append(NebulaSkin)
except ImportError as e:
    print(f"[skins] «Туманность» недоступна: {e}")


class SkinManager:
    """Хранит доступные скины и текущий выбор."""

    def __init__(self, gpu: bool, default_key: str):
        # Скины, которым нужна видеокарта, доступны только в режиме OpenGL.
        self.skins = [cls() for cls in SKINS if gpu or not cls.needs_gpu]
        keys = [s.key for s in self.skins]
        self.index = keys.index(default_key) if default_key in keys else 0

    @property
    def current(self) -> Skin:
        # Без видеокарты «туманность» недоступна: пустой скин, чтобы игра не падала.
        return self.skins[self.index] if self.skins else Skin()

    def init_gl(self, display) -> None:
        for skin in self.skins:
            skin.init_gl(display)
