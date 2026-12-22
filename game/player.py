"""Данные игрока: ник, опыт и уровень, очки звёзд, валюты. Не зависит от pygame."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import config

SCORE_KEYS = ("WS", "BS", "QS")                 # очки белых / голубых / квантовых звёзд
CURRENCY_KEYS = ("credits", "hydrogen", "crystals")


# --- уровни -------------------------------------------------------------------------
# Переход с уровня L на L+1 стоит XP_STEP * L опыта: 1→2 = 50, 2→3 = 100, 3→4 = 150...
# Значит, чтобы достичь уровня L с нуля, нужно XP_STEP * L * (L - 1) / 2 опыта.

def xp_to_advance(level: int) -> int:
    """Сколько опыта нужно, чтобы перейти с уровня level на следующий."""
    return config.XP_STEP * level


def xp_for_level(level: int) -> int:
    """Суммарный опыт, при котором достигается уровень level (уровень 1 = 0 опыта)."""
    level = max(1, min(level, config.MAX_LEVEL))
    return config.XP_STEP * level * (level - 1) // 2


def level_for_xp(xp: int) -> int:
    """Уровень по суммарному опыту (1..MAX_LEVEL)."""
    level = 1
    while level < config.MAX_LEVEL and xp >= xp_for_level(level + 1):
        level += 1
    return level


@dataclass
class Player:
    nickname: str = config.DEFAULT_NICKNAME
    xp: int = 0                                     # суммарный опыт
    scores: dict = field(default_factory=lambda: {k: 0 for k in SCORE_KEYS})
    currencies: dict = field(default_factory=lambda: dict(config.START_CURRENCIES))

    # --- уровень ----------------------------------------------------------------------
    @property
    def level(self) -> int:
        return level_for_xp(self.xp)

    @property
    def xp_in_level(self) -> int:
        """Опыт, набранный внутри текущего уровня."""
        return self.xp - xp_for_level(self.level)

    @property
    def xp_needed(self) -> int:
        """Сколько всего нужно на текущем уровне до следующего (0 — максимальный уровень)."""
        return 0 if self.level >= config.MAX_LEVEL else xp_to_advance(self.level)

    def add_xp(self, amount: int) -> int:
        """Добавить опыт. Возвращает, на сколько уровней вырос игрок."""
        before = self.level
        self.xp = max(0, min(self.xp + int(amount), xp_for_level(config.MAX_LEVEL)))
        return self.level - before

    # --- ник ----------------------------------------------------------------------------
    @staticmethod
    def clean_nickname(text: str) -> str:
        return " ".join(text.split())[: config.NICKNAME_MAX_LEN]

    def rename(self, text: str) -> bool:
        name = self.clean_nickname(text)
        if not name:
            return False
        self.nickname = name
        return True

    # --- сохранение ----------------------------------------------------------------------
    def to_dict(self) -> dict:
        return {"nickname": self.nickname, "xp": self.xp,
                "scores": dict(self.scores), "currencies": dict(self.currencies)}

    @classmethod
    def from_dict(cls, data: dict) -> "Player":
        """Читает сохранение; отсутствующие поля берутся по умолчанию (новые версии игры)."""
        p = cls()
        p.nickname = cls.clean_nickname(str(data.get("nickname", p.nickname))) or p.nickname
        p.xp = max(0, int(data.get("xp", 0)))
        for k in SCORE_KEYS:
            p.scores[k] = int(data.get("scores", {}).get(k, 0))
        for k in CURRENCY_KEYS:
            p.currencies[k] = int(data.get("currencies", {}).get(k, p.currencies[k]))
        return p
